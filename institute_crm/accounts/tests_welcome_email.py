"""Focused tests for student-admission welcome email + first-login password change.

No real network calls: providers are mocked. Console/mock delivery retained.
"""
from __future__ import annotations

import re

from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Branch, Role, User
from accounts.services import AuthService, UserService
from accounts.services.email_provider import EmailMessage, EmailSendResult
from accounts.services.welcome_email import (
    WELCOME_EMAIL_SUBJECT,
    STATUS_DISABLED,
    STATUS_FAILED,
    STATUS_NOT_CONFIGURED,
    STATUS_SENT,
    STATUS_TEST_MODE_BLOCKED,
    WelcomeEmailConfig,
    WelcomeEmailContext,
    render_welcome_html,
    render_welcome_text,
    send_admission_welcome,
    sanitize_diagnostic,
)

CREATE_URL = "/api/v1/accounts/users/create-student/"
LOGIN_URL = "/api/v1/accounts/auth/login/"
ME_URL = "/api/v1/accounts/auth/me/"
CHANGE_URL = "/api/v1/accounts/auth/change-password/"
PROFILE_URL = "/api/v1/accounts/auth/profile/"

WELCOME_SETTINGS = dict(
    WELCOME_EMAIL_ENABLED=True,
    WELCOME_EMAIL_TEST_MODE=False,
    WELCOME_EMAIL_TEST_RECIPIENTS="",
    EMAIL_PROVIDER="console",
    DEFAULT_FROM_EMAIL="no-reply@verified.example.com",
    EMAIL_FROM_NAME="Infinite Graphix Technologies Private Limited",
    STUDENT_PORTAL_LOGIN_URL="http://localhost:5173",
    INSTITUTE_NAME="Infinite Graphix Technologies Private Limited",
)


class FakeProvider:
    """Mock provider capturing messages; never touches the network."""

    name = "fake"

    def __init__(self, *, ok=True, raise_exc=None, seen=None):
        self.ok = ok
        self.raise_exc = raise_exc
        self.seen = seen if seen is not None else []
        self.calls = 0

    def send(self, message: EmailMessage) -> EmailSendResult:
        self.calls += 1
        self.seen.append(message)
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.ok:
            return EmailSendResult(ok=True, provider=self.name, provider_message_id="msg-1")
        return EmailSendResult(ok=False, provider=self.name, error_code="provider_error", error_message="boom")


def _make_actor():
    role = Role.objects.create(code=Role.SUPER_ADMIN, name="Super Admin")
    branch = Branch.objects.create(code="BR", name="Branch", city="X", address="X", phone="1", email="b@x.com")
    actor = User.objects.create_user(username="admin", email="admin@x.com", password="Str0ngPass!23", role=role, branch=branch)
    Role.objects.get_or_create(code=Role.STUDENT, defaults={"name": "Student"})
    return actor, branch


# --------------------------------------------------------------- template

class WelcomeTemplateTests(TransactionTestCase):
    def setUp(self):
        self.ctx = WelcomeEmailContext(
            student_name="Asha <Kumar> & Co",
            reg_no='ENR/"X"&1',
            username="asha<x>",
            temporary_password="P@ss<w0rd>&\"'!",
            portal_url="http://localhost:5173",
        )

    def test_subject_and_exact_wording_and_placeholders(self):
        text = render_welcome_text(self.ctx, institute_name="Infinite Graphix Technologies Private Limited")
        self.assertEqual(WELCOME_EMAIL_SUBJECT, "Welcome to the Graphix Family! | Student Portal Login Details")
        for needle in [
            "Dear Asha <Kumar> & Co,",
            "Greetings from Infinite Graphix Technologies Private Limited!",
            "Welcome to the Graphix Family!",
            "We are pleased to provide you with access to our Registration & Placement Portal. Please find your login details below:",
            "Student Portal Login Details:",
            "Registration ID: ENR/\"X\"&1",
            "Username: asha<x>",
            "Password: P@ss<w0rd>&\"'!",
            "Login Link: http://localhost:5173",
            "Kindly log in to the portal to check your registration details and access placement-related information.",
            "Once again, welcome to Graphix Family! We wish you all the best for your training and placement journey.",
            "Thank you for joining us!",
            "Regards,\nTeam Graphix Technologies",
        ]:
            self.assertIn(needle, text, needle)
        # paragraph breaks preserved
        self.assertIn("\n\nStudent Portal Login Details:\n\n", text)

    def test_html_escapes_all_interpolated_values_and_has_plain_text(self):
        html = render_welcome_html(self.ctx, institute_name="Infinite <Graphix>")
        # raw unescaped interpolations must not appear
        for raw in ["Asha <Kumar> & Co", 'ENR/"X"&1', "asha<x>", "P@ss<w0rd>&\"'!", "Infinite <Graphix>"]:
            self.assertNotIn(raw, html, raw)
        # escaped forms present
        self.assertIn("Asha &lt;Kumar&gt; &amp; Co", html)
        self.assertIn("asha&lt;x&gt;", html)
        self.assertNotIn("P@ss<w0rd>", html)
        # responsive + accessible
        self.assertIn('lang="en"', html)
        self.assertIn("viewport", html)
        self.assertIn("Sign in to the portal", html)
        # no tracking pixels / attachments
        self.assertNotIn("tracking", html.lower().replace("x-apple-disable-message-reformatting", ""))
        # plain-text alternative is produced separately and consistent
        text = render_welcome_text(self.ctx, institute_name="Infinite <Graphix>")
        self.assertIn("Welcome to the Graphix Family!", text)
        self.assertNotIn("<html", text)

    def test_only_http_links_become_anchors(self):
        ctx = WelcomeEmailContext(
            student_name="X", reg_no="R", username="u",
            temporary_password="p", portal_url="javascript:alert(1)",
        )
        html = render_welcome_html(ctx, institute_name="I")
        self.assertNotIn("javascript:alert(1)</a>", html)
        self.assertNotIn('href="javascript:', html)


# ----------------------------------------------------- config / test mode

class WelcomeConfigTests(TransactionTestCase):
    def _cfg(self, **kw):
        base = dict(
            enabled=True, provider="console", test_mode=False, test_recipients=(),
            from_email="no-reply@verified.example.com", from_name="X",
            portal_url="http://localhost:5173", institute_name="I",
        )
        base.update(kw)
        return WelcomeEmailConfig(**base)

    def test_disabled_by_default(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="a@x.com", config=self._cfg(enabled=False), provider=provider,
        )
        self.assertEqual(status.status, STATUS_DISABLED)
        self.assertFalse(status.sent)
        self.assertEqual(provider.calls, 0)

    def test_test_mode_fails_closed_with_empty_allowlist(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="student@x.com", config=self._cfg(test_mode=True, test_recipients=()),
            provider=provider,
        )
        self.assertEqual(status.status, STATUS_TEST_MODE_BLOCKED)
        self.assertEqual(provider.calls, 0)

    def test_test_mode_sends_only_to_allowlist_not_student(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="student@x.com",
            config=self._cfg(test_mode=True, test_recipients=("test@example.com",)),
            provider=provider,
        )
        self.assertEqual(status.status, STATUS_SENT)
        self.assertEqual(provider.calls, 1)
        to = provider.seen[0].to
        self.assertEqual(to, ["test@example.com"])
        self.assertNotIn("student@x.com", to)
        # personalized to the real student even though routed to a test inbox
        self.assertIn("Registration ID: R", provider.seen[0].text)

    def test_missing_sender_config(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="a@x.com", config=self._cfg(from_email=""), provider=provider,
        )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("DEFAULT_FROM_EMAIL", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_ses_sender_references_verified_domain(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="a@x.com", config=self._cfg(provider="ses", from_email=""), provider=provider,
        )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("SES_FROM_EMAIL", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_ses_region(self):
        provider = FakeProvider()
        with override_settings(AWS_SES_REGION="", AWS_REGION=""):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password="p",
                student_email="a@x.com", config=self._cfg(provider="ses"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("AWS_SES_REGION", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_resend_api_key(self):
        provider = FakeProvider()
        with override_settings(RESEND_API_KEY=""):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password="p",
                student_email="a@x.com", config=self._cfg(provider="resend"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("RESEND_API_KEY", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_resend_sender_references_verified_domain(self):
        provider = FakeProvider()
        with override_settings(RESEND_API_KEY="re_test_key_0000000000000000"):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password="p",
                student_email="a@x.com", config=self._cfg(provider="resend", from_email=""), provider=provider,
            )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("RESEND_FROM_EMAIL", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_portal_url_config(self):
        provider = FakeProvider()
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="a@x.com", config=self._cfg(portal_url=""), provider=provider,
        )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertEqual(provider.calls, 0)

    def test_missing_smtp_credentials(self):
        provider = FakeProvider()
        with override_settings(EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD=""):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password="p",
                student_email="a@x.com", config=self._cfg(provider="smtp"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("EMAIL_HOST_USER", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_missing_gmail_app_password(self):
        provider = FakeProvider()
        with override_settings(EMAIL_HOST_USER="g@gmail.com", EMAIL_HOST_PASSWORD=""):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password="p",
                student_email="a@x.com", config=self._cfg(provider="smtp"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_NOT_CONFIGURED)
        self.assertIn("EMAIL_HOST_PASSWORD", status.reason)
        self.assertEqual(provider.calls, 0)

    def test_provider_error_does_not_raise_and_does_not_leak_secrets(self):
        app_pw = "gmail-app-password-not-real"
        pw = "TempP@ssw0rd!xyz"
        provider = FakeProvider(raise_exc=RuntimeError(f"provider exploded app_password={app_pw} pw={pw}"))
        with override_settings(EMAIL_HOST_USER="g@gmail.com", EMAIL_HOST_PASSWORD=app_pw):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password=pw,
                student_email="a@x.com", config=self._cfg(provider="smtp"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_FAILED)
        self.assertNotIn(app_pw, status.reason or "")
        self.assertNotIn(pw, status.reason or "")
        self.assertIsNotNone(status.follow_up)

    def test_resend_provider_error_does_not_leak_key_or_password(self):
        api_key = "re_test_supersecretKEY123456"
        pw = "TempP@ssw0rd!xyz"
        provider = FakeProvider(raise_exc=RuntimeError(f"provider exploded key={api_key} pw={pw}"))
        with override_settings(RESEND_API_KEY=api_key):
            status = send_admission_welcome(
                student_name="A", reg_no="R", username="u", temporary_password=pw,
                student_email="a@x.com", config=self._cfg(provider="resend"), provider=provider,
            )
        self.assertEqual(status.status, STATUS_FAILED)
        self.assertNotIn(api_key, status.reason or "")
        self.assertNotIn(pw, status.reason or "")
        self.assertIsNotNone(status.follow_up)

    def test_provider_returns_failure_result(self):
        provider = FakeProvider(ok=False)
        status = send_admission_welcome(
            student_name="A", reg_no="R", username="u", temporary_password="p",
            student_email="a@x.com", config=self._cfg(), provider=provider,
        )
        self.assertEqual(status.status, STATUS_FAILED)
        self.assertFalse(status.sent)


class SanitizeTests(TransactionTestCase):
    def test_sanitize_strips_secrets(self):
        out = sanitize_diagnostic("boom key=re_abcdef123456 password=hunter2", secrets=("hunter2",))
        self.assertNotIn("re_abcdef123456", out)
        self.assertNotIn("hunter2", out)


# ---------------------------------------------- admission integration

@override_settings(**WELCOME_SETTINGS)
class AdmissionWelcomeIntegrationTests(TransactionTestCase):
    def setUp(self):
        self.client = APIClient()
        self.actor, self.branch = _make_actor()
        self.client.force_authenticate(self.actor)

    def _payload(self, **kw):
        base = dict(
            first_name="Asha", last_name="Kumar", email="asha@x.com",
            branch=str(self.branch.pk), reg_no="ENR-1",
        )
        base.update(kw)
        return base

    def test_successful_admission_sends_one_message_after_commit(self):
        seen = []
        provider = FakeProvider(seen=seen)
        # patch provider factory used by welcome email service
        from unittest.mock import patch
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            # prove nothing is sent before commit: inspect inside provider
            original_send = provider.send

            def send_and_check(message):
                # called on_commit: user row is durable
                match = re.search(r"Username: (.+)", message.text)
                username = match.group(1).strip() if match else ""
                self.assertIn("@", username)
                self.assertTrue(User.objects.filter(username=username).exists())
                return original_send(message)

            provider.send = send_and_check
            res = self.client.post(CREATE_URL, self._payload(), format="json")

        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(provider.calls, 1, seen)
        msg = seen[0]
        self.assertEqual(msg.subject, WELCOME_EMAIL_SUBJECT)
        self.assertIn("Registration ID: ENR-1", msg.text)
        created_username = res.data["user"]["username"]
        self.assertIn("@", created_username)
        self.assertIn(f"Username: {created_username}", msg.text)
        self.assertIn("Password: ", msg.text)
        self.assertIn("Login Link: http://localhost:5173", msg.text)
        self.assertTrue(msg.html and "<html" in msg.html)
        # response carries truthful email status, NOT a password
        data = res.data
        body = str(data)
        self.assertNotIn("temporary_password", body)
        self.assertNotIn("Password", str(data.get("user", {})))
        self.assertIn("welcome_email", data)
        self.assertEqual(data["welcome_email"]["status"], STATUS_SENT)
        self.assertTrue(data["welcome_email"]["sent"])
        # no plaintext password leaked in the API payload
        m = re.search(r"Password: (.+)", msg.text)
        temp_pw = m.group(1).strip()
        self.assertTrue(temp_pw)
        self.assertNotIn(temp_pw, body)

    def test_failed_admission_sends_none_and_rolls_back(self):
        provider = FakeProvider()
        from unittest.mock import patch
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            # invalid installment schedule -> transaction rolls back
            res = self.client.post(
                CREATE_URL,
                self._payload(agreed_fee=100, installments=[{"due_date": "2030-01-01", "amount": 999}], num_installments=1),
                format="json",
            )
        self.assertGreaterEqual(res.status_code, 400)
        self.assertEqual(provider.calls, 0)
        self.assertFalse(User.objects.filter(email__iexact="asha@x.com").exists())

    def test_email_error_does_not_roll_back_committed_admission(self):
        provider = FakeProvider(raise_exc=RuntimeError("smtp down key=re_supersecretKEY123456"))
        from unittest.mock import patch
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self.client.post(CREATE_URL, self._payload(), format="json")
        self.assertEqual(res.status_code, 201, res.data)
        # admission persisted
        self.assertTrue(User.objects.filter(username=res.data["user"]["username"], email="asha@x.com").exists())
        # truthful failed status, no rollback, no secret leak
        self.assertEqual(res.data["welcome_email"]["status"], STATUS_FAILED)
        self.assertFalse(res.data["welcome_email"]["sent"])
        self.assertTrue(res.data["welcome_email"]["needs_follow_up"])
        self.assertNotIn("re_supersecretKEY123456", str(res.data))

    def test_password_and_key_never_logged(self):
        secret_key = "re_supersecretKEY123456"
        seen = []
        provider = FakeProvider(raise_exc=RuntimeError(f"leak key={secret_key}"), seen=seen)
        from unittest.mock import patch
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertLogs("institute_crm", level="DEBUG") as logs:
                res = self.client.post(CREATE_URL, self._payload(), format="json")
        self.assertEqual(res.status_code, 201, res.data)
        joined = "\n".join(logs.output)
        # secret key never logged
        self.assertNotIn(secret_key, joined)
        # temporary password never logged
        m = re.search(r"Password: (.+)", seen[0].text) if seen else None
        if m:
            self.assertNotIn(m.group(1).strip(), joined)
        # no credential-bearing body logged
        self.assertNotIn("Registration ID: ENR-1", joined + str(res.data))

    def test_no_password_in_response_and_must_change_password_set(self):
        from unittest.mock import patch
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self.client.post(CREATE_URL, self._payload(), format="json")
        self.assertEqual(res.status_code, 201)
        data = res.data
        self.assertNotIn("temporary_password", data)
        self.assertNotIn("password", data["user"])  # write-only
        self.assertNotIn("password", data["student_profile"])
        user = User.objects.get(username=data["user"]["username"])
        self.assertTrue(user.must_change_password)
        # a strong password was set server-side (not the removed predictable preset)
        self.assertFalse(user.check_password("Welcome@123"))
        self.assertTrue(user.has_usable_password())


# --------------------------------------- first-login password replacement

@override_settings(**WELCOME_SETTINGS)
class FirstLoginPasswordChangeTests(TransactionTestCase):
    def setUp(self):
        self.client = APIClient()
        self.actor, self.branch = _make_actor()
        self.admin = APIClient()
        self.admin.force_authenticate(self.actor)

    def test_temp_password_then_forced_replacement_without_breaking_auth(self):
        seen = []
        provider = FakeProvider(seen=seen)
        from unittest.mock import patch
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self.admin.post(
                CREATE_URL,
                dict(first_name="Asha", last_name="Kumar", email="asha@x.com", branch=str(self.branch.pk), reg_no="ENR-9"),
                format="json",
            )
        self.assertEqual(res.status_code, 201, res.data)
        msg = seen[0]
        temp_pw = re.search(r"Password: (.+)", msg.text).group(1).strip()
        username = re.search(r"Username: (.+)", msg.text).group(1).strip()

        # student can still authenticate with the temporary password
        login = self.client.post(LOGIN_URL, {"username": username, "password": temp_pw}, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        access = login.data["access"]
        self.assertTrue(login.data["user"]["must_change_password"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        # but cannot use protected resources until replacing the temporary password
        blocked = self.client.get(PROFILE_URL)
        self.assertEqual(blocked.status_code, 403, blocked.data)

        # me + change-password remain reachable
        me = self.client.get(ME_URL)
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.data["must_change_password"])

        # replace temporary password using existing change-password flow
        new_pw = "MyOwn!Str0ngPass99"
        changed = self.client.post(CHANGE_URL, {
            "old_password": temp_pw, "new_password": new_pw, "confirm_password": new_pw,
        }, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)

        user = User.objects.get(username=username)
        self.assertFalse(user.must_change_password)

        # protected resources now work
        ok = self.client.get(PROFILE_URL)
        self.assertEqual(ok.status_code, 200, ok.data)

        # and re-authentication uses the NEW password, not the temporary one
        relogin = APIClient().post(LOGIN_URL, {"username": username, "password": new_pw}, format="json")
        self.assertEqual(relogin.status_code, 200)
        old = APIClient().post(LOGIN_URL, {"username": username, "password": temp_pw}, format="json")
        self.assertEqual(old.status_code, 401)
