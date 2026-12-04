"""
Small, provider-agnostic email adapter.

Admission logic never talks to a concrete provider. It builds an
:class:`EmailMessage` and hands it to an :class:`EmailProvider`. The active
provider is chosen by ``settings.EMAIL_PROVIDER``:

* ``console`` (default) - development / automated tests. No network, no secrets.
  Emits *sanitized* diagnostics only; it never logs message bodies, which may
  contain a one-time credential.
* ``smtp`` - send through Django's configured email backend. The project
  configures ``django.core.mail.backends.smtp.EmailBackend`` for Gmail SMTP
  (``smtp.gmail.com``, port 587, TLS). The Gmail username, app password and
  sender address are read ONLY from backend settings/environment
  (``EMAIL_HOST_USER`` / ``EMAIL_HOST_PASSWORD`` / ``DEFAULT_FROM_EMAIL``;
  env ``GMAIL_USERNAME`` / ``GMAIL_APP_PASSWORD`` / ``GMAIL_FROM_EMAIL``).
  Credentials are never exposed to clients, logged, echoed in errors, or
  written to tracked files. Swapping providers requires no change to admission
  logic - implement :class:`EmailProvider` and register it.

Sending is only attempted when ``settings.WELCOME_EMAIL_ENABLED`` is true, the
caller (``WelcomeEmailService``) has validated configuration, and Gmail SMTP
credentials are present. Nothing here ever makes a network call in tests;
providers are injected/mocked. No real email is sent without credentials.

Security notes
--------------
* Never log ``message.html`` / ``message.text`` - they contain a temporary
  password. Only sanitized metadata is logged.
* :func:`sanitize_diagnostic` strips secrets (app password, password) and truncates.
* No attachments, no tracking pixels.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

logger = logging.getLogger("institute_crm.accounts.email")

#: Provider identifiers (``settings.EMAIL_PROVIDER``).
PROVIDER_CONSOLE = "console"
PROVIDER_SMTP = "smtp"

#: Safe, actionable guidance shown when a message cannot be delivered. Never
#: contains a secret; staff are pointed at the existing account-recovery flow.
ACCOUNT_RECOVERY_HINT = (
    "Use the existing account recovery process (Forgot password on the sign-in "
    "page) to issue a fresh password, then share sign-in details securely with "
    "the student."
)

_MAX_DIAGNOSTIC = 300
_SECRET_PATTERNS = [
    # Bearer-token-shaped keys, generic bearer tokens, app passwords, anything labelled secret.
    re.compile(r"re_[A-Za-z0-9_-]{6,}", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|app[_-]?password|secret|token|password)\s*[:=]\s*\S+"),
]


def sanitize_diagnostic(text: object, *, secrets: tuple[str, ...] = ()) -> str:
    """Return a short, secret-free diagnostic string.

    Strips known secret values, common credential patterns, newlines and any
    credential-bearing content before the message reaches logs or API output.
    """
    if text is None:
        return ""
    out = str(text)
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("***", out)
    # Collapse whitespace; never retain newlines that could smuggle content.
    out = re.sub(r"\s+", " ", out).strip()
    if len(out) > _MAX_DIAGNOSTIC:
        out = out[:_MAX_DIAGNOSTIC] + "..."
    return out


@dataclass(frozen=True)
class EmailMessage:
    """A single transactional email. No attachments; no tracking."""

    to: list[str]
    subject: str
    html: str
    text: str
    from_email: str
    from_name: str
    #: Optional safe header metadata; never carries secrets.
    headers: dict[str, str] = field(default_factory=dict)

    def safe_summary(self) -> dict[str, object]:
        """Non-sensitive description for sanitized logging."""
        return {
            "recipient_count": len(self.to),
            "subject": sanitize_diagnostic(self.subject),
            "from_domain": _domain_of(self.from_email),
        }


@dataclass(frozen=True)
class EmailSendResult:
    """Outcome of a provider send attempt. Contains no secrets."""

    ok: bool
    provider: str
    provider_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None


def _domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].lower() if address and "@" in address else ""


class EmailProvider(ABC):
    """Implement to plug in any delivery backend."""

    name: str = "base"

    @abstractmethod
    def send(self, message: EmailMessage) -> EmailSendResult:
        """Deliver ``message``. Raise-free: return ``EmailSendResult(ok=False, ...)``."""
        ...


class ConsoleEmailProvider(EmailProvider):
    """Development / test provider.

    Performs no delivery and no network. Emits a sanitized one-line summary;
    it deliberately does NOT print the body or any credential.
    """

    name = PROVIDER_CONSOLE

    def send(self, message: EmailMessage) -> EmailSendResult:
        logger.info(
            "[console-email] would send %s (provider=%s recipients=%d from_domain=%s) "
            "- body withheld (may contain a one-time credential)",
            message.subject,
            self.name,
            len(message.to),
            _domain_of(message.from_email),
        )
        return EmailSendResult(ok=True, provider=self.name, provider_message_id=None)


class SMTPEmailProvider(EmailProvider):
    """Send through Django's configured email backend (Gmail SMTP).

    Uses ``django.core.mail`` so ``settings.EMAIL_BACKEND`` applies; the project
    configures ``django.core.mail.backends.smtp.EmailBackend`` for Gmail
    (``smtp.gmail.com``, port 587, TLS). The Gmail username, app password and
    sender address come only from backend settings/environment; they are never
    logged, returned, or echoed in errors. All provider errors are caught at
    this boundary and re-raised as a sanitized :class:`EmailSendResult`.

    No network call is attempted unless Gmail SMTP credentials are configured.
    """

    name = PROVIDER_SMTP

    def send(self, message: EmailMessage) -> EmailSendResult:
        from django.conf import settings
        from django.core.mail import EmailMultiAlternatives

        host_user = str(getattr(settings, "EMAIL_HOST_USER", "") or "").strip()
        host_password = str(getattr(settings, "EMAIL_HOST_PASSWORD", "") or "").strip()

        # SECRETS: stripped from diagnostics; never logged or returned.
        secrets = tuple(s for s in (host_password, host_user) if s)

        if not host_user or not host_password:
            return EmailSendResult(
                ok=False, provider=self.name, error_code="not_configured",
                error_message=(
                    "Gmail SMTP credentials are not configured on the backend "
                    "(EMAIL_HOST_USER / EMAIL_HOST_PASSWORD). No mail was attempted."
                ),
            )

        try:
            msg = EmailMultiAlternatives(
                subject=message.subject,
                body=message.text,
                from_email=_format_from(message.from_name, message.from_email),
                to=list(message.to),
                headers=dict(message.headers) or None,
            )
            msg.attach_alternative(message.html, "text/html")
            sent = msg.send(fail_silently=False)
            ok = bool(sent)
            if not ok:
                return EmailSendResult(
                    ok=False, provider=self.name, error_code="not_sent",
                    error_message="The SMTP backend reported no messages sent.",
                )
            return EmailSendResult(ok=True, provider=self.name, provider_message_id=None)
        except Exception as exc:  # noqa: BLE001 - provider boundary: sanitize & swallow
            safe = sanitize_diagnostic(exc, secrets=secrets)
            code = type(exc).__name__
            logger.warning(
                "SMTP delivery failed provider=%s code=%s recipients=%d from_domain=%s "
                "detail=%s",
                self.name, code, len(message.to), _domain_of(message.from_email), safe,
            )
            return EmailSendResult(
                ok=False, provider=self.name, error_code=code, error_message=safe,
            )


def _format_from(name: str, email: str) -> str:
    name = (name or "").strip()
    if name:
        # Prevent header injection; quotes stripped.
        safe_name = name.replace('"', "").replace("\r", "").replace("\n", "")
        return f"{safe_name} <{email}>"
    return email


def get_email_provider(provider_name: str | None) -> EmailProvider:
    """Construct the configured provider. Unknown names fall back to console."""
    name = (provider_name or PROVIDER_CONSOLE).strip().lower()
    if name == PROVIDER_SMTP:
        return SMTPEmailProvider()
    return ConsoleEmailProvider()
