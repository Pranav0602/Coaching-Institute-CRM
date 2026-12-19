"""
Student-admission welcome email.

Sends exactly one professional welcome message after a new student admission
has **committed**. Provider-agnostic (see ``email_provider``); nothing here
touches HTTP, DRF, the ORM beyond reading already-created values, or the DB
transaction. Network delivery is kept outside the DB transaction by the caller
(``UserService.create_student`` registers delivery on ``transaction.on_commit``).

Security posture
----------------
* The temporary password is passed in process memory only, long enough to
  render + deliver; it is never persisted, logged, returned to callers, or put
  in API responses. HTML output escapes every interpolated value.
* Sending requires ``WELCOME_EMAIL_ENABLED=true``. Nothing sends by default.
* Test mode (``WELCOME_EMAIL_TEST_MODE``) is *fail closed*: an explicit
  allowlist in ``WELCOME_EMAIL_TEST_RECIPIENTS`` is required; mail goes ONLY
  to those test addresses, never silently to the student's real address. One
  student's credentials per message; no shared-inbox digests.
* Sender must be on an SES-verified domain (``EMAIL_PROVIDER=ses``, the
  production path; boto3 uses the host's credential chain - e.g. the
  Elastic Beanstalk instance role, never env-var keys), on a Resend-verified
  domain (``EMAIL_PROVIDER=resend``, interim path while SES production
  access is pending; key from ``RESEND_API_KEY`` env only), or, for the legacy
  ``smtp`` provider, a configured SMTP account. Configuration is validated
  before sending; failures return a safe, actionable status and never raise
  into the admission flow.
* Email errors never roll back a committed admission.

Exact Graphix wording is preserved; only the four documented placeholders are
substituted. No fee balances, documents, attachments or tracking pixels.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from django.conf import settings

from accounts.services.email_provider import (
    ACCOUNT_RECOVERY_HINT,
    EmailMessage,
    EmailSendResult,
    PROVIDER_CONSOLE,
    PROVIDER_RESEND,
    PROVIDER_SES,
    PROVIDER_SMTP,
    get_email_provider,
    sanitize_diagnostic,
)

logger = logging.getLogger("institute_crm.accounts.welcome_email")

# ---------------------------------------------------------------- constants

WELCOME_EMAIL_SUBJECT = "Welcome to the Graphix Family! | Student Portal Login Details"

DEFAULT_INSTITUTE_NAME = "Infinite Graphix Technologies Private Limited"

# Delivery statuses returned to callers (truthful; never implies rollback).
STATUS_SENT = "sent"
STATUS_FAILED = "failed"
STATUS_DISABLED = "disabled"
STATUS_NOT_CONFIGURED = "not_configured"
STATUS_TEST_MODE_BLOCKED = "test_mode_blocked"
STATUS_SCHEDULED = "scheduled"
STATUS_SKIPPED = "skipped"

_RECOVERY_GUIDANCE = (
    "The student account was created. " + ACCOUNT_RECOVERY_HINT
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class WelcomeEmailContext:
    """Everything needed to personalize the message. Holds a secret transiently."""

    student_name: str
    reg_no: str
    username: str
    temporary_password: str
    portal_url: str


@dataclass(frozen=True)
class WelcomeEmailStatus:
    """Truthful, secret-free delivery status for API responses + staff UI."""

    status: str
    provider: str | None = None
    reason: str | None = None
    follow_up: str | None = None
    test_mode: bool = False

    @property
    def sent(self) -> bool:
        return self.status == STATUS_SENT

    @property
    def needs_follow_up(self) -> bool:
        return self.status != STATUS_SENT

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "sent": self.sent,
            "needs_follow_up": self.needs_follow_up,
            "provider": self.provider,
            "reason": self.reason,
            "follow_up": self.follow_up,
            "test_mode": self.test_mode,
        }


# ------------------------------------------------------------------ template

def _placeholders(ctx: WelcomeEmailContext) -> dict[str, str]:
    return {
        "[Student Name]": ctx.student_name,
        "[Registration ID]": ctx.reg_no,
        "[Username]": ctx.username,
        "[Password]": ctx.temporary_password,
        "[Student Portal Link]": ctx.portal_url,
    }


def _body_paragraphs(ctx: WelcomeEmailContext, institute_name: str) -> list[str]:
    """Ordered paragraphs of raw (unescaped) text; escaping happens at render."""
    s = _placeholders(ctx)
    return [
        f"Dear {s['[Student Name]']},",
        f"Greetings from {institute_name}!",
        "Welcome to the Graphix Family!",
        (
            "We are pleased to provide you with access to our Registration & "
            "Placement Portal. Please find your login details below:"
        ),
        "Student Portal Login Details:",
        (
            f"Registration ID: {s['[Registration ID]']}\n"
            f"Username: {s['[Username]']}\n"
            f"Password: {s['[Password]']}\n"
            f"Login Link: {s['[Student Portal Link]']}"
        ),
        (
            "Kindly log in to the portal to check your registration details and "
            "access placement-related information."
        ),
        (
            "Once again, welcome to Graphix Family! We wish you all the best for "
            "your training and placement journey."
        ),
        "Thank you for joining us!",
        "Regards,\nTeam Graphix Technologies",
    ]


def render_welcome_text(ctx: WelcomeEmailContext, *, institute_name: str) -> str:
    """Plain-text alternative, consistent with the HTML body."""
    return "\n\n".join(_body_paragraphs(ctx, institute_name)).strip() + "\n"


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _render_paragraph(raw: str) -> str:
    """Render one escaped paragraph; newlines -> <br>; link the login URL.

    The login-link line is only rendered as an anchor when its value is a valid
    http(s) URL; otherwise it stays inert escaped text. No scheme other than
    http/https can become an ``href``.
    """
    escaped = _esc(raw)
    lines = escaped.split("\n")
    out_lines = []
    for line in lines:
        if line.startswith("Login Link: "):
            url_escaped = line[len("Login Link: "):].strip()
            url_plain = html.unescape(url_escaped)
            if _valid_http_url(url_plain):
                # href uses the escaped form; scheme already validated.
                out_lines.append(
                    f'Login Link: <a href="{url_escaped}" style="color:#2563EB;">{url_escaped}</a>'
                )
            else:
                out_lines.append(line)
        else:
            out_lines.append(line)
    return "<br>".join(out_lines)


def render_welcome_html(ctx: WelcomeEmailContext, *, institute_name: str) -> str:
    """Responsive, accessible HTML. Every interpolated value is HTML-escaped.

    Built from the same ordered paragraphs as the plain-text alternative, so the
    two versions stay consistent. Restrained Graphix styling: inline CSS, single
    column, max width, readable typography, a clear accessible sign-in link.
    No images, no tracking pixels, no attachments. The portal URL scheme is
    validated by the caller.
    """
    name = _esc(institute_name)
    paragraphs = _body_paragraphs(ctx, institute_name)
    # Defense in depth: only an http(s) portal URL may become an href; otherwise '#'.
    portal_href = _esc(ctx.portal_url) if _valid_http_url(ctx.portal_url) else "#"

    rendered = []
    for raw in paragraphs:
        rendered.append(f'<p style="margin:0 0 14px 0;">{_render_paragraph(raw)}</p>')
    body_paras = "\n              ".join(rendered)

    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="light">
<meta name="x-apple-disable-message-reformatting">
<title>{_esc(WELCOME_EMAIL_SUBJECT)}</title>
</head>
<body style="margin:0; padding:0; background:#F4F6FB; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif; color:#1F2933;">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background:#F4F6FB;">
    <tr>
      <td align="center" style="padding:24px 12px;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px; background:#FFFFFF; border:1px solid #E4E7EC; border-radius:10px;">
          <tr>
            <td style="padding:24px 28px; border-bottom:3px solid #2563EB;">
              <span style="font-size:18px; font-weight:700; color:#1D2B4F; letter-spacing:0.2px;">{name}</span>
              <div style="font-size:12px; color:#52607A; margin-top:4px;">Registration &amp; Placement Portal</div>
            </td>
          </tr>
          <tr>
            <td style="padding:24px 28px 8px 28px; font-size:15px; line-height:1.6;">
              {body_paras}
              <p style="margin:6px 0 18px 0; text-align:center;">
                <a href="{portal_href}" role="button" aria-label="Sign in to the student portal"
                   style="display:inline-block; background:#2563EB; color:#FFFFFF; text-decoration:none; font-weight:600; padding:12px 24px; border-radius:8px; font-size:15px;">Sign in to the portal</a>
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


# ------------------------------------------------------------ configuration

@dataclass(frozen=True)
class WelcomeEmailConfig:
    enabled: bool
    provider: str
    test_mode: bool
    test_recipients: tuple[str, ...]
    from_email: str
    from_name: str
    portal_url: str
    institute_name: str


def _setting(name: str, default: str = "") -> str:
    value = getattr(settings, name, None)
    if value is None:
        return default
    return str(value)


def _bool_setting(name: str, default: bool = False) -> bool:
    raw = getattr(settings, name, default)
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _split_recipients(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, (list, tuple, set)):
        items = [str(x) for x in raw]
    else:
        items = str(raw).split(",")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        addr = item.strip().lower()
        if addr and _EMAIL_RE.match(addr) and addr not in seen:
            seen.add(addr)
            out.append(addr)
    return tuple(out)


def load_config() -> WelcomeEmailConfig:
    return WelcomeEmailConfig(
        enabled=_bool_setting("WELCOME_EMAIL_ENABLED", False),
        provider=(_setting("EMAIL_PROVIDER", PROVIDER_CONSOLE).strip().lower() or PROVIDER_CONSOLE),
        test_mode=_bool_setting("WELCOME_EMAIL_TEST_MODE", True),
        test_recipients=_split_recipients(getattr(settings, "WELCOME_EMAIL_TEST_RECIPIENTS", "")),
        # Sender address (SES-verified domain address); backend-only, from environment.
        from_email=_setting("DEFAULT_FROM_EMAIL", "").strip(),
        # Display name defaults to the institute name when empty.
        from_name=_setting("EMAIL_FROM_NAME", "").strip(),
        portal_url=_setting("STUDENT_PORTAL_LOGIN_URL", "").strip(),
        institute_name=_setting("INSTITUTE_NAME", DEFAULT_INSTITUTE_NAME).strip() or DEFAULT_INSTITUTE_NAME,
    )


def _valid_http_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except Exception:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _validate_sender(address: str) -> bool:
    return bool(address) and bool(_EMAIL_RE.match(address))


# --------------------------------------------------------------- public API

def send_admission_welcome(
    *,
    student_name: str,
    reg_no: str,
    username: str,
    temporary_password: str,
    student_email: str | None = None,
    config: WelcomeEmailConfig | None = None,
    provider=None,
) -> WelcomeEmailStatus:
    """Send exactly one welcome email for a newly committed admission.

    Never raises; returns a truthful :class:`WelcomeEmailStatus`. The
    ``temporary_password`` is used only to render + deliver and is not retained.
    """
    cfg = config or load_config()

    if not cfg.enabled:
        return WelcomeEmailStatus(
            status=STATUS_DISABLED, provider=cfg.provider,
            reason="Welcome email is disabled (WELCOME_EMAIL_ENABLED is not true).",
            follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
        )

    # --- validate configuration before sending; safe actionable error -------
    if cfg.provider == PROVIDER_SMTP:
        if not _setting("EMAIL_HOST_USER", "").strip():
            return WelcomeEmailStatus(
                status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
                reason=(
                    "EMAIL_HOST_USER is not set on the backend. Add the SMTP username "
                    "to backend environment configuration; never commit "
                    "it, and never paste credentials into chat or logs."
                ),
                follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
            )
        if not _setting("EMAIL_HOST_PASSWORD", "").strip():
            return WelcomeEmailStatus(
                status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
                reason=(
                    "EMAIL_HOST_PASSWORD is not set on the backend. Add the SMTP "
                    "password to backend environment configuration; never commit it, "
                    "and never paste credentials into chat or logs."
                ),
                follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
            )
    if cfg.provider == PROVIDER_RESEND:
        if not _setting("RESEND_API_KEY", "").strip():
            return WelcomeEmailStatus(
                status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
                reason=(
                    "RESEND_API_KEY is not set on the backend. Add the Resend API "
                    "key to backend environment configuration; never commit it, "
                    "and never paste credentials into chat or logs."
                ),
                follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
            )
    if cfg.provider == PROVIDER_SES:
        ses_region = (
            _setting("AWS_SES_REGION", "").strip() or _setting("AWS_REGION", "").strip()
        )
        if not ses_region:
            return WelcomeEmailStatus(
                status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
                reason=(
                    "No SES region is configured. Set AWS_SES_REGION (the region "
                    "where your SES domain identity is verified, e.g. ap-southeast-2) "
                    "in backend environment configuration."
                ),
                follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
            )
    if not _validate_sender(cfg.from_email):
        sender_reason = (
            "No valid sender address is configured. Set SES_FROM_EMAIL (or "
            "DEFAULT_FROM_EMAIL) to an address on your SES-verified domain."
            if cfg.provider == PROVIDER_SES else
            "No valid sender address is configured. Set RESEND_FROM_EMAIL (or "
            "DEFAULT_FROM_EMAIL) to an address on a domain verified in Resend "
            "(Resend dashboard > Domains), or onboarding@resend.dev for an "
            "owner-only test send."
            if cfg.provider == PROVIDER_RESEND else
            "No valid sender address is configured. Set DEFAULT_FROM_EMAIL to the "
            "SMTP account address or a configured alias."
        )
        return WelcomeEmailStatus(
            status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
            reason=sender_reason,
            follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
        )
    if not cfg.from_name:
        # Non-fatal default; sender address is what must be verified.
        sender_name = DEFAULT_INSTITUTE_NAME
    else:
        sender_name = cfg.from_name
    if not _valid_http_url(cfg.portal_url):
        return WelcomeEmailStatus(
            status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
            reason=(
                "STUDENT_PORTAL_LOGIN_URL is not set to a valid http(s) student sign-in URL."
            ),
            follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
        )

    # --- recipients: test mode is fail closed -------------------------------
    if cfg.test_mode:
        if not cfg.test_recipients:
            return WelcomeEmailStatus(
                status=STATUS_TEST_MODE_BLOCKED, provider=cfg.provider,
                reason=(
                    "WELCOME_EMAIL_TEST_MODE is on but WELCOME_EMAIL_TEST_RECIPIENTS is "
                    "empty. Configure explicit test recipients; refusing to send."
                ),
                follow_up=_RECOVERY_GUIDANCE, test_mode=True,
            )
        recipients = list(cfg.test_recipients)
    else:
        student = (student_email or "").strip().lower()
        if not _EMAIL_RE.match(student):
            return WelcomeEmailStatus(
                status=STATUS_NOT_CONFIGURED, provider=cfg.provider,
                reason="The student has no valid email address; cannot deliver.",
                follow_up=_RECOVERY_GUIDANCE, test_mode=False,
            )
        recipients = [student]

    # --- build message (escaping handled in renderer) -----------------------
    ctx = WelcomeEmailContext(
        student_name=(student_name or "").strip() or username,
        reg_no=reg_no or "",
        username=username or "",
        temporary_password=temporary_password or "",
        portal_url=cfg.portal_url,
    )
    text_body = render_welcome_text(ctx, institute_name=cfg.institute_name)
    html_body = render_welcome_html(ctx, institute_name=cfg.institute_name)

    message = EmailMessage(
        to=recipients,
        subject=WELCOME_EMAIL_SUBJECT,
        html=html_body,
        text=text_body,
        from_email=cfg.from_email,
        from_name=sender_name,
    )

    active_provider = provider or get_email_provider(cfg.provider)

    # SECRET (smtp/resend providers only): API key / app password; stripped
    # from any diagnostic. Never logged/returned. SES uses the host credential
    # chain - no secret here.
    provider_secret = (
        _setting("EMAIL_HOST_PASSWORD", "").strip()
        if cfg.provider == PROVIDER_SMTP else
        _setting("RESEND_API_KEY", "").strip()
        if cfg.provider == PROVIDER_RESEND else ""
    )

    try:
        result: EmailSendResult = active_provider.send(message)
    except Exception as exc:  # noqa: BLE001 - provider boundary: never propagate
        safe = sanitize_diagnostic(
            exc, secrets=(provider_secret, temporary_password, ctx.username, *recipients)
        )
        logger.warning(
            "welcome_email delivery failed provider=%s code=%s recipients=%d detail=%s",
            active_provider.name, type(exc).__name__, len(recipients), safe,
        )
        return WelcomeEmailStatus(
            status=STATUS_FAILED, provider=active_provider.name,
            reason=f"Email provider error: {safe}" if safe else "Email provider error.",
            follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
        )

    if result.ok:
        return WelcomeEmailStatus(
            status=STATUS_SENT, provider=result.provider,
            reason=None, follow_up=None, test_mode=cfg.test_mode,
        )

    safe_reason = sanitize_diagnostic(
        result.error_message, secrets=(provider_secret, temporary_password, ctx.username, *recipients)
    )
    return WelcomeEmailStatus(
        status=STATUS_FAILED, provider=result.provider,
        reason=(
            f"Email provider could not deliver ({sanitize_diagnostic(result.error_code)})."
            + (f" {safe_reason}" if safe_reason else "")
        ).strip(),
        follow_up=_RECOVERY_GUIDANCE, test_mode=cfg.test_mode,
    )


class WelcomeEmailService:
    """Focused admission welcome-email service (provider-agnostic).

    Thin wrapper exposing the exact template + single send entry point so
    admission logic depends on a stable service, not a concrete provider.
    """

    subject = WELCOME_EMAIL_SUBJECT

    @staticmethod
    def render_text(ctx: WelcomeEmailContext, *, institute_name: str) -> str:
        return render_welcome_text(ctx, institute_name=institute_name)

    @staticmethod
    def render_html(ctx: WelcomeEmailContext, *, institute_name: str) -> str:
        return render_welcome_html(ctx, institute_name=institute_name)

    @staticmethod
    def send_admission_welcome(**kwargs) -> WelcomeEmailStatus:
        return send_admission_welcome(**kwargs)
