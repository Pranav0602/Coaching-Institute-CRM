"""
Small, provider-agnostic email adapter.

Admission logic never talks to a concrete provider. It builds an
:class:`EmailMessage` and hands it to an :class:`EmailProvider`. The active
provider is chosen by ``settings.EMAIL_PROVIDER``:

* ``console`` (default) - development / automated tests. No network, no secrets.
  Emits *sanitized* diagnostics only; it never logs message bodies, which may
  contain a one-time credential.
* ``ses`` - send via the Amazon SES ``SendEmail`` API (boto3). The sender
  address must belong to a domain/identity verified in SES (in
  ``settings.AWS_SES_REGION``). No SMTP credentials exist;
  boto3 resolves credentials from the default chain (on Elastic Beanstalk,
  the instance role, which needs ``ses:SendEmail`` only - never put SES or
  IAM keys in env vars). This is the production provider.
* ``resend`` - send via the Resend HTTP API (``POST https://api.resend.com/emails``,
  stdlib HTTPS, no SDK dependency). Interim production provider while Amazon
  SES production access is pending: the sender must belong to a domain
  verified in Resend (or Resend's ``onboarding@resend.dev`` test sender,
  which can only deliver to the Resend account owner). The API key comes
  ONLY from backend settings/environment (``settings.RESEND_API_KEY``);
  never logged, echoed in errors, or written to tracked files. Flip
  ``EMAIL_PROVIDER`` back to ``ses`` once SES access is granted - no code
  change needed.
* ``smtp`` - send through Django's configured email backend (retained for
  local development / legacy setups, e.g. Gmail SMTP or SES SMTP
  credentials). Host/credentials come ONLY from backend settings/environment
  (``EMAIL_HOST_USER`` / ``EMAIL_HOST_PASSWORD`` / ``DEFAULT_FROM_EMAIL``).
  Credentials are never exposed to clients, logged, echoed in errors, or
  written to tracked files. Swapping providers requires no change to admission
  logic - implement :class:`EmailProvider` and register it.

Sending is only attempted when ``settings.WELCOME_EMAIL_ENABLED`` is true, the
caller (``WelcomeEmailService``) has validated configuration, and (for
``smtp`` / ``resend``) credentials are present. Nothing here ever makes a network call in
tests; providers are injected/mocked. No real email is sent without
credentials/configuration.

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
PROVIDER_SES = "ses"
PROVIDER_RESEND = "resend"

#: Resend send endpoint. Stdlib HTTPS only - no SDK dependency to install/pin.
RESEND_API_URL = "https://api.resend.com/emails"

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


class SESEmailProvider(EmailProvider):
    """Send via the Amazon SES ``SendEmail`` API (boto3).

    The ``From`` address must be on an SES-verified domain/identity in
    ``settings.AWS_SES_REGION`` (falling back to ``AWS_REGION``). Credentials
    come from boto3's default chain - on Elastic Beanstalk that is the
    instance role (grant it ``ses:SendEmail``); locally it may be env vars
    or a shared profile. No credential values are read, logged, or returned
    here. All provider errors are caught at this boundary and returned as a
    sanitized :class:`EmailSendResult` (SES error code included, e.g.
    ``MessageRejected`` when the sender identity is not verified).

    ``client`` is injectable for tests so no network call is ever made there.
    """

    name = PROVIDER_SES

    def __init__(self, client=None, *, region_name: str | None = None):
        self._client = client
        self._region_name = region_name

    def _ses_client(self):
        if self._client is not None:
            return self._client
        import boto3

        from django.conf import settings

        region = (
            self._region_name
            or str(getattr(settings, "AWS_SES_REGION", "") or "").strip()
            or str(getattr(settings, "AWS_REGION", "") or "").strip()
        )
        return boto3.client("ses", region_name=region or None)

    def send(self, message: EmailMessage) -> EmailSendResult:
        try:
            client = self._ses_client()
        except Exception as exc:  # noqa: BLE001 - provider boundary
            return EmailSendResult(
                ok=False, provider=self.name, error_code="not_configured",
                error_message=(
                    "SES client could not be created (boto3/credentials/region). "
                    "No mail was attempted."
                ),
            )
        try:
            response = client.send_email(
                Source=_format_from(message.from_name, message.from_email),
                Destination={"ToAddresses": list(message.to)},
                Message={
                    "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                    "Body": {
                        "Html": {"Data": message.html, "Charset": "UTF-8"},
                        "Text": {"Data": message.text, "Charset": "UTF-8"},
                    },
                },
            )
            message_id = (response or {}).get("MessageId")
            if not message_id:
                return EmailSendResult(
                    ok=False, provider=self.name, error_code="not_sent",
                    error_message="SES SendEmail returned no MessageId.",
                )
            return EmailSendResult(
                ok=True, provider=self.name, provider_message_id=str(message_id),
            )
        except Exception as exc:  # noqa: BLE001 - provider boundary: sanitize & swallow
            safe = sanitize_diagnostic(exc)
            code = _ses_error_code(exc) or type(exc).__name__
            logger.warning(
                "SES delivery failed provider=%s code=%s recipients=%d from_domain=%s "
                "detail=%s",
                self.name, code, len(message.to), _domain_of(message.from_email), safe,
            )
            return EmailSendResult(
                ok=False, provider=self.name, error_code=code, error_message=safe,
            )


def _ses_error_code(exc: BaseException) -> str:
    """Extract the SES error code from a botocore ClientError, if present."""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = (response.get("Error") or {}).get("Code")
        if code:
            return str(code)
    return ""


class _ResendTransportError(Exception):
    """HTTP failure from the Resend API, with the response body captured.

    The body is read inside the transport, while the response stream is
    still open — by the time a bare ``HTTPError`` reaches the provider's
    exception handler its stream may no longer be readable, which would
    lose Resend's actionable ``{"name": ..., "message": ...}`` error. The
    body may echo request fragments; callers must sanitize before logging.
    """

    def __init__(self, status_code: int, body: str):
        super().__init__(f"Resend HTTP {status_code}")
        self.status_code = status_code
        self.body = body


def _resend_default_transport(payload: dict, api_key: str, timeout: float) -> dict:
    """POST ``payload`` to the Resend API (stdlib HTTPS). Returns parsed JSON.

    Raises ``_ResendTransportError`` on HTTP failure (body captured) and the
    raw ``URLError`` on network failure; the provider boundary maps and
    sanitizes every error. The payload may contain a one-time credential -
    never log it.
    """
    import json
    import urllib.error
    import urllib.request

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        RESEND_API_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Resend's edge rejects requests without a User-Agent (403 /
            # Cloudflare 1010); urllib's default "Python-urllib" signature
            # is a common trigger, so send an explicit product UA.
            "User-Agent": "institute-crm/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            error_body = exc.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - stream may already be consumed
            error_body = ""
        raise _ResendTransportError(exc.code, error_body) from None
    return json.loads(body) if body.strip() else {}


def _resend_error_details(
    exc: BaseException, *, secrets: tuple[str, ...] = ()
) -> tuple[str, str]:
    """Extract (error_code, safe_message) from a Resend transport failure.

    Handles the shapes seen at this boundary: a ``response`` dict with an
    SES-style ``Error.Code``/``Error.Message`` or a Resend-style
    ``name``/``message``, a ``code`` attribute, and
    ``urllib.error.HTTPError`` whose body carries Resend's JSON error shape
    (``{"statusCode": ..., "name": ..., "message": ...}``). `str(HTTPError)`
    alone is just ``"HTTP Error 403: Forbidden"`` — the actionable Resend
    message lives in the body, so it is read (once) and sanitized here.
    Returns ``("", "")`` when nothing usable is present; callers fall back
    to the exception type/message. Never raises, never leaks a secret.
    """
    # Transport-captured body (see _ResendTransportError): the reliable path.
    captured_body = getattr(exc, "body", None)
    if isinstance(captured_body, str):
        fallback = str(getattr(exc, "status_code", "") or "")
        if captured_body.strip():
            try:
                import json

                parsed = json.loads(captured_body)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                err_code = parsed.get("name") or parsed.get("statusCode") or fallback
                return (
                    str(err_code),
                    sanitize_diagnostic(
                        parsed.get("message") or parsed.get("error"), secrets=secrets
                    ),
                )
            return fallback, sanitize_diagnostic(captured_body, secrets=secrets)
        return fallback, ""

    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        err = response.get("Error") or {}
        code = err.get("Code") or response.get("name")
        message = err.get("Message") or response.get("message") or response.get("error")
        return (
            str(code) if code else "",
            sanitize_diagnostic(message, secrets=secrets) if message else "",
        )

    fallback_code = ""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        fallback_code = code
    elif isinstance(code, int):
        fallback_code = str(code)

    read = getattr(exc, "read", None)
    if callable(read):
        try:
            import json

            raw = exc.read()
            text = (
                raw.decode("utf-8", errors="replace")
                if isinstance(raw, (bytes, bytearray))
                else str(raw or "")
            )
            if text.strip():
                try:
                    parsed = json.loads(text)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    err_code = parsed.get("name") or parsed.get("statusCode")
                    return (
                        str(err_code) if err_code else fallback_code,
                        sanitize_diagnostic(
                            parsed.get("message") or parsed.get("error"), secrets=secrets
                        ),
                    )
                # Non-JSON body: surface it sanitized rather than dropping it.
                return fallback_code, sanitize_diagnostic(text, secrets=secrets)
        except Exception:  # noqa: BLE001 - best-effort diagnostics only
            pass
    return fallback_code, ""


class ResendEmailProvider(EmailProvider):
    """Send via the Resend HTTP API - interim provider until SES production access.

    The ``From`` address must be on a domain verified in Resend (Resend
    dashboard > Domains), or be Resend's ``onboarding@resend.dev`` test
    sender (owner-only delivery). The API key (``settings.RESEND_API_KEY``)
    is read ONLY from backend settings/environment; it is sent as a Bearer
    token and never logged, returned, or echoed in errors. All provider
    errors are caught at this boundary and returned as a sanitized
    :class:`EmailSendResult` (Resend error name included, e.g.
    ``validation_error`` when the sender domain is not verified).

    ``transport`` is injectable for tests so no network call is ever made
    there; the default transport is stdlib HTTPS (no SDK dependency).
    """

    name = PROVIDER_RESEND

    def __init__(self, api_key=None, *, transport=None, timeout=None):
        self._api_key = api_key
        self._transport = transport
        self._timeout = timeout

    def _key(self) -> str:
        if self._api_key is not None:
            return str(self._api_key).strip()
        from django.conf import settings

        return str(getattr(settings, "RESEND_API_KEY", "") or "").strip()

    def _timeout_seconds(self) -> float:
        if self._timeout is not None:
            return self._timeout
        from django.conf import settings

        try:
            return float(getattr(settings, "EMAIL_TIMEOUT", 10) or 10)
        except (TypeError, ValueError):
            return 10

    def send(self, message: EmailMessage) -> EmailSendResult:
        api_key = self._key()
        if not api_key:
            return EmailSendResult(
                ok=False, provider=self.name, error_code="not_configured",
                error_message=(
                    "RESEND_API_KEY is not configured on the backend. "
                    "No mail was attempted."
                ),
            )

        payload: dict[str, object] = {
            "from": _format_from(message.from_name, message.from_email),
            "to": list(message.to),
            "subject": message.subject,
            "html": message.html,
            "text": message.text,
        }
        if message.headers:
            payload["headers"] = dict(message.headers)

        transport = self._transport or _resend_default_transport
        try:
            response = transport(payload, api_key, self._timeout_seconds())
            message_id = (response or {}).get("id") if isinstance(response, dict) else None
            if not message_id:
                return EmailSendResult(
                    ok=False, provider=self.name, error_code="not_sent",
                    error_message="Resend API returned no message id.",
                )
            return EmailSendResult(
                ok=True, provider=self.name, provider_message_id=str(message_id),
            )
        except Exception as exc:  # noqa: BLE001 - provider boundary: sanitize & swallow
            # SECRET (Resend API key): stripped from diagnostics; never logged/returned.
            # Prefer Resend's own error name/message from the HTTP body
            # (e.g. validation_error "domain is not verified") over the bare
            # "HTTP Error 403: Forbidden" that str(HTTPError) gives.
            code, safe = _resend_error_details(exc, secrets=(api_key,))
            if not safe:
                safe = sanitize_diagnostic(exc, secrets=(api_key,))
            code = code or type(exc).__name__
            logger.warning(
                "Resend delivery failed provider=%s code=%s recipients=%d from_domain=%s "
                "detail=%s",
                self.name, code, len(message.to), _domain_of(message.from_email), safe,
            )
            return EmailSendResult(
                ok=False, provider=self.name, error_code=code, error_message=safe,
            )


class SMTPEmailProvider(EmailProvider):
    """Send through Django's configured email backend (SMTP).

    Uses ``django.core.mail`` so ``settings.EMAIL_BACKEND`` applies (default
    ``django.core.mail.backends.smtp.EmailBackend``). Retained for local
    development / legacy setups (e.g. Gmail SMTP, or SES SMTP credentials
    with host ``email-smtp.<region>.amazonaws.com``). Production uses the
    ``ses`` provider above. Credentials come only from backend
    settings/environment; they are never logged, returned, or echoed in
    errors. All provider errors are caught at this boundary and returned as
    a sanitized :class:`EmailSendResult`.

    No network call is attempted unless SMTP credentials are configured.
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
                    "SMTP credentials are not configured on the backend "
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
    if name == PROVIDER_SES:
        return SESEmailProvider()
    if name == PROVIDER_RESEND:
        return ResendEmailProvider()
    if name == PROVIDER_SMTP:
        return SMTPEmailProvider()
    return ConsoleEmailProvider()
