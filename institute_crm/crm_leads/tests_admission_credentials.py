"""Focused tests: initial login credentials during lead admission.

Covers staff-provided vs generated username/password, project validation rules,
uniqueness, email handling, atomicity, authorization, the Gmail SMTP welcome-email
integration, and no-plaintext / no-log guarantees. No real network calls.
"""
from __future__ import annotations

from unittest.mock import patch

from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Branch, Role, User
from accounts.services.email_provider import EmailMessage, EmailSendResult
from accounts.services.welcome_email import STATUS_FAILED, STATUS_SENT
from academics.models import Batch, Course
from crm_leads.models import Lead
from crm_leads.services.lead_service import LeadService
from institute_crm.exceptions import ConflictError, PermissionDeniedError, ValidationFailed

CONVERT_URL = "/api/v1/crm/leads/{pk}/convert/"

WELCOME_SETTINGS = dict(
    WELCOME_EMAIL_ENABLED=True,
    WELCOME_EMAIL_TEST_MODE=False,
    WELCOME_EMAIL_TEST_RECIPIENTS="",
    EMAIL_PROVIDER="smtp",
    EMAIL_HOST_USER="crm-tests@gmail.example",
    EMAIL_HOST_PASSWORD="not-a-real-gmail-app-password-0000",
    DEFAULT_FROM_EMAIL="no-reply@verified.example.com",
    EMAIL_FROM_NAME="Infinite Graphix Technologies Private Limited",
    STUDENT_PORTAL_LOGIN_URL="http://localhost:5173",
    INSTITUTE_NAME="Infinite Graphix Technologies Private Limited",
)

STRONG_PW = "Sup3r!SecretPass"


class FakeProvider:
    name = "smtp"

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


class AdmissionCredentialsTests(TransactionTestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            code="BR", name="Campus", city="X", address="X", phone="1", email="b@x.com"
        )
        self.course = Course.objects.create(code="C1", title="Course", total_fee=10000, duration_months=12)
        self.batch = Batch.objects.create(
            course=self.course, branch=self.branch, code="B1", name="Batch",
            start_date="2026-01-01", end_date="2026-12-31", max_capacity=40,
        )
        self.admin_role = Role.objects.create(code=Role.SUPER_ADMIN, name="Admin")
        self.student_role = Role.objects.create(code=Role.STUDENT, name="Student")
        self.actor = User.objects.create_user(
            username="admin", email="admin@x.com", password=STRONG_PW,
            role=self.admin_role, branch=self.branch,
        )
        self.lead = Lead.objects.create(
            name="Asha Kumar", email="asha@x.com", phone="9999999999",
            branch=self.branch, course=self.course, stage=Lead.STAGE_NEW,
        )

    def _convert(self, **kw):
        args = dict(
            lead_id=self.lead.id, course_id=self.course.id, batch_id=self.batch.id,
            agreed_fee=10000, created_by_user=self.actor,
        )
        args.update(kw)
        return LeadService.convert_lead_to_student(**args)

    # ----------------------------------------------------- credential setup

    def test_staff_provided_username_and_password_used(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert(username="asha.student", password=STRONG_PW)

        user = User.objects.get(username="asha.student")
        self.assertEqual(user.email, "asha@x.com")
        self.assertEqual(user.role_code, Role.STUDENT)
        # credentials tied to the correct student account
        from crm_leads.models import Admission
        self.assertEqual(Admission.objects.get().student_user_id, user.id)
        self.assertEqual(user.username, res["username"])
        # password stored HASHED, not plaintext
        self.assertNotEqual(user.password, STRONG_PW)
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password(STRONG_PW))
        self.assertFalse(user.check_password("wrong"))
        # no plaintext persisted anywhere on the user
        self.assertNotIn(STRONG_PW, str(user.password))
        # one-time value returned once by this admission flow
        self.assertEqual(res["temporary_password"], STRONG_PW)
        self.assertTrue(res["must_change_password"])
        self.assertTrue(user.must_change_password)

    def test_generated_username_and_password_when_omitted(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert()

        username = res["username"]
        self.assertTrue(username.startswith("Asha_Kumar@"), username)
        # generated username is unique + points at a real student account
        self.assertTrue(User.objects.filter(username=username).exists())
        self.assertEqual(User.objects.filter(username__iexact=username).count(), 1)
        # generated password strong + hashed, NOT predictable preset
        pw = res["temporary_password"]
        self.assertGreaterEqual(len(pw), 12)
        self.assertNotEqual(pw, "Pass@123456")
        self.assertFalse(User.objects.get(username=username).check_password("Pass@123456"))
        self.assertTrue(User.objects.get(username=username).check_password(pw))
        self.assertTrue(res["must_change_password"])

    def test_username_mode_default_and_custom(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            default_res = self._convert(username_mode="default", username="")
        self.assertRegex(
            default_res["username"],
            r"^Asha_Kumar@ENR_BR_\d{4}_[A-F0-9]{5}$",
            default_res["username"],
        )
        self.assertNotIn("/", default_res["username"])

        lead2 = Lead.objects.create(
            name="Custom Student", email="custom@x.com", phone="9999999998",
            branch=self.branch, course=self.course, stage=Lead.STAGE_NEW,
        )
        with patch("accounts.services.welcome_email.get_email_provider", return_value=FakeProvider()):
            custom_res = self._convert(
                lead_id=lead2.id, username_mode="custom", username="custom.student", password=STRONG_PW,
            )
        self.assertEqual(custom_res["username"], "custom.student")

    def test_custom_username_mode_rejects_blank_invalid_and_duplicate(self):
        for bad in ("", "   ", "bad name", "name/with/slash"):
            lead = Lead.objects.create(
                name="Invalid User", email=f"invalid-{len(bad)}@x.com", phone="1",
                branch=self.branch, course=self.course, stage=Lead.STAGE_NEW,
            )
            with self.assertRaises(ValidationFailed, msg=bad):
                self._convert(lead_id=lead.id, username_mode="custom", username=bad, password=STRONG_PW)

        User.objects.create_user(username="taken.custom", email="taken-custom@x.com", password=STRONG_PW)
        lead = Lead.objects.create(
            name="Duplicate User", email="duplicate-custom@x.com", phone="1",
            branch=self.branch, course=self.course, stage=Lead.STAGE_NEW,
        )
        with self.assertRaises(ConflictError):
            self._convert(lead_id=lead.id, username_mode="custom", username="TAKEN.CUSTOM", password=STRONG_PW)

    def test_blank_username_and_password_generate(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert(username="   ", password="")
        self.assertTrue(res["username"].startswith("Asha_Kumar@"))
        self.assertTrue(res["temporary_password"])

    def test_generated_username_is_unique_across_students(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            r1 = self._convert()
            lead2 = Lead.objects.create(
                name="Asha Kumar", email="asha2@x.com", phone="8888888888",
                branch=self.branch, course=self.course, stage=Lead.STAGE_NEW,
            )
            r2 = self._convert(lead_id=lead2.id)
        self.assertNotEqual(r1["username"], r2["username"])

    # --------------------------------------------------------------- validation

    def test_duplicate_username_rejected_and_nothing_created(self):
        User.objects.create_user(username="taken", email="t@x.com", password=STRONG_PW, role=self.student_role)
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(ConflictError):
                self._convert(username="taken", password=STRONG_PW)
        # no student created for the lead; no email; lead not admitted
        self.assertFalse(User.objects.filter(email__iexact="asha@x.com").exists())
        self.assertEqual(provider.calls, 0)
        self.lead.refresh_from_db()
        self.assertNotEqual(self.lead.stage, Lead.STAGE_ADMITTED)
        self.assertEqual(User.objects.filter(email__iexact="asha@x.com").count(), 0)

    def test_duplicate_username_case_insensitive(self):
        User.objects.create_user(username="AshaStudent", email="t@x.com", password=STRONG_PW, role=self.student_role)
        with self.assertRaises(ConflictError):
            self._convert(username="ashastudent", password=STRONG_PW)

    def test_invalid_username_rejected(self):
        for bad in ["bad name", "name/with/slash", "", "x" * 151]:
            if bad == "":
                continue  # blank -> generate
            with self.assertRaises(ValidationFailed, msg=bad):
                self._convert(username=bad, password=STRONG_PW)
            self.assertFalse(User.objects.filter(email__iexact="asha@x.com").exists())
            self.lead.refresh_from_db()
            self.assertNotEqual(self.lead.stage, Lead.STAGE_ADMITTED)
            # reset for next iteration
            self.lead.stage = Lead.STAGE_NEW
            self.lead.save(update_fields=["stage"])

    def test_weak_password_rejected_and_nothing_created(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            for weak in ["short", "12345678", "password", "password123"]:
                with self.assertRaises(ValidationFailed, msg=weak):
                    self._convert(username="asha.student", password=weak)
                self.assertFalse(User.objects.filter(username="asha.student").exists())
                self.assertEqual(provider.calls, 0)
        self.lead.refresh_from_db()
        self.assertNotEqual(self.lead.stage, Lead.STAGE_ADMITTED)

    def test_password_similar_to_username_rejected(self):
        with self.assertRaises(ValidationFailed):
            self._convert(username="ashakumar", password="ashakumar123")

    # -------------------------------------------------------------- email rules

    def test_missing_email_rejected_no_partial_state(self):
        Lead.objects.filter(pk=self.lead.pk).update(email="")
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(ValidationFailed):
                self._convert(username="asha.student", password=STRONG_PW)
        self.assertFalse(User.objects.filter(username="asha.student").exists())
        self.assertEqual(provider.calls, 0)
        self.lead.refresh_from_db()
        self.assertNotEqual(self.lead.stage, Lead.STAGE_ADMITTED)

    def test_invalid_email_rejected_no_partial_state(self):
        Lead.objects.filter(pk=self.lead.pk).update(email="not-an-email")
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(ValidationFailed):
                self._convert(username="asha.student", password=STRONG_PW)
        self.assertFalse(User.objects.filter(username="asha.student").exists())
        self.assertEqual(provider.calls, 0)

    def test_email_already_registered_conflict(self):
        User.objects.create_user(username="someone", email="asha@x.com", password=STRONG_PW, role=self.student_role)
        with self.assertRaises(ConflictError):
            self._convert(username="asha.student", password=STRONG_PW)
        self.assertFalse(User.objects.filter(username="asha.student").exists())

    # ------------------------------------------------------------- atomicity

    def test_admission_failure_rolls_back_account_and_sends_no_email(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(Exception):
                # invalid installment schedule -> whole transaction rolls back
                self._convert(
                    username="asha.student", password=STRONG_PW,
                    agreed_fee=100, installments=[{"due_date": "2030-01-01", "amount": 999}],
                    num_installments=1,
                )
        self.assertFalse(User.objects.filter(username="asha.student").exists())
        self.assertFalse(User.objects.filter(email__iexact="asha@x.com").exists())
        self.assertEqual(provider.calls, 0)
        self.lead.refresh_from_db()
        self.assertNotEqual(self.lead.stage, Lead.STAGE_ADMITTED)

    # ------------------------------------------------------- email delivery

    @override_settings(**WELCOME_SETTINGS)
    def test_credentials_sent_via_gmail_smtp_integration_after_commit(self):
        seen = []
        provider = FakeProvider(seen=seen)
        original = provider.send

        def send_and_check(message):
            # called on_commit: student row is durable
            self.assertTrue(User.objects.filter(username="asha.student").exists())
            self.lead.refresh_from_db()
            self.assertEqual(self.lead.stage, Lead.STAGE_ADMITTED)
            return original(message)

        provider.send = send_and_check
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert(username="asha.student", password=STRONG_PW)

        self.assertEqual(provider.calls, 1, seen)
        msg = seen[0]
        # delivered to the student's email address
        self.assertEqual(msg.to, ["asha@x.com"])
        # the message carries the exact credentials
        self.assertIn("Username: asha.student", msg.text)
        self.assertIn(f"Password: {STRONG_PW}", msg.text)
        self.assertEqual(msg.from_email, WELCOME_SETTINGS["DEFAULT_FROM_EMAIL"])
        # truthful secret-free status
        self.assertEqual(res["welcome_email"]["status"], STATUS_SENT, res["welcome_email"])
        self.assertTrue(res["welcome_email"]["sent"])
        self.assertNotIn(STRONG_PW, str(res["welcome_email"]))

    @override_settings(**WELCOME_SETTINGS)
    def test_generated_credentials_are_the_ones_emailed(self):
        seen = []
        provider = FakeProvider(seen=seen)
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert()
        msg = seen[0]
        self.assertIn(f"Username: {res['username']}", msg.text)
        self.assertIn(f"Password: {res['temporary_password']}", msg.text)
        # emailed password == the one that actually works
        self.assertTrue(User.objects.get(username=res["username"]).check_password(res["temporary_password"]))

    @override_settings(**WELCOME_SETTINGS)
    def test_email_delivery_failure_does_not_roll_back_or_leak(self):
        secret_key = WELCOME_SETTINGS["EMAIL_HOST_PASSWORD"]
        provider = FakeProvider(raise_exc=RuntimeError(f"smtp down key={secret_key} pw={STRONG_PW}"))
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertLogs("institute_crm", level="DEBUG") as logs:
                res = self._convert(username="asha.student", password=STRONG_PW)

        # admission persisted
        self.assertTrue(User.objects.filter(username="asha.student", email="asha@x.com").exists())
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.stage, Lead.STAGE_ADMITTED)
        # truthful failed status, no rollback
        self.assertEqual(res["welcome_email"]["status"], STATUS_FAILED)
        self.assertFalse(res["welcome_email"]["sent"])
        self.assertTrue(res["welcome_email"]["needs_follow_up"])
        # no secrets in response or logs
        self.assertNotIn(secret_key, str(res))
        self.assertNotIn(STRONG_PW, str(res["welcome_email"]))
        joined = "\n".join(logs.output)
        self.assertNotIn(secret_key, joined)
        self.assertNotIn(STRONG_PW, joined)

    @override_settings(**WELCOME_SETTINGS)
    def test_provider_failure_result_does_not_roll_back(self):
        provider = FakeProvider(ok=False)
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = self._convert(username="asha.student", password=STRONG_PW)
        self.assertEqual(res["welcome_email"]["status"], STATUS_FAILED)
        self.assertTrue(User.objects.filter(username="asha.student").exists())

    def test_email_not_sent_when_admission_invalid(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(ValidationFailed):
                self._convert(username="bad name", password=STRONG_PW)
        self.assertEqual(provider.calls, 0)

    # ------------------------------------------------------- no secret leaks

    @override_settings(**WELCOME_SETTINGS)
    def test_no_plaintext_password_in_logs(self):
        # provider raises -> a sanitized log line is emitted; password must not appear
        provider = FakeProvider(raise_exc=RuntimeError("boom"))
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertLogs("institute_crm", level="DEBUG") as logs:
                self._convert(username="asha.student", password=STRONG_PW)
        joined = "\n".join(logs.output)
        self.assertNotIn(STRONG_PW, joined)

    def test_plaintext_password_not_persisted(self):
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            self._convert(username="asha.student", password=STRONG_PW)
        user = User.objects.get(username="asha.student")
        # only a hash is stored; no plaintext field
        self.assertNotEqual(user.password, STRONG_PW)
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        for field in user._meta.fields:
            self.assertNotIn(STRONG_PW, str(getattr(user, field.name, "")))

    # --------------------------------------------------------- authorization

    def test_unauthorized_role_cannot_admit_or_set_credentials(self):
        teacher_role = Role.objects.create(code=Role.TEACHER, name="Teacher")
        teacher = User.objects.create_user(
            username="t", email="t@x.com", password=STRONG_PW, role=teacher_role, branch=self.branch,
        )
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            with self.assertRaises(PermissionDeniedError):
                self._convert(created_by_user=teacher, username="asha.student", password=STRONG_PW)
        self.assertFalse(User.objects.filter(username="asha.student").exists())
        self.assertEqual(provider.calls, 0)

    def test_receptionist_and_counsellor_are_authorized(self):
        for i, (role_code, email) in enumerate(
            [(Role.RECEPTIONIST, "r@x.com"), (Role.ADMISSION_COUNSELOR, "c@x.com")]
        ):
            role = Role.objects.create(code=role_code, name=role_code)
            staff = User.objects.create_user(
                username=role_code, email=email, password=STRONG_PW, role=role, branch=self.branch,
            )
            lead = Lead.objects.create(
                name="N", email=f"n{i}@x.com", phone="1", branch=self.branch,
                course=self.course, stage=Lead.STAGE_NEW,
            )
            provider = FakeProvider()
            with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
                LeadService.convert_lead_to_student(
                    lead_id=lead.id, course_id=self.course.id, batch_id=self.batch.id,
                    agreed_fee=10000, created_by_user=staff,
                    username=f"stu{i}", password=STRONG_PW,
                )
            self.assertTrue(User.objects.filter(username=f"stu{i}").exists())

    # -------------------------------------------------------------- API level

    @override_settings(**WELCOME_SETTINGS)
    def test_api_convert_accepts_username_and_password(self):
        client = APIClient()
        client.force_authenticate(self.actor)
        provider = FakeProvider()
        with patch("accounts.services.welcome_email.get_email_provider", return_value=provider):
            res = client.post(
                CONVERT_URL.format(pk=self.lead.id),
                {
                    "course_id": str(self.course.id), "batch_id": str(self.batch.id),
                    "agreed_fee": "10000.00",
                    "username": "asha.student", "password": STRONG_PW,
                },
                format="json",
            )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertTrue(User.objects.filter(username="asha.student").exists())
        body = str(res.data)
        self.assertIn("welcome_email", res.data["data"] if isinstance(res.data, dict) and "data" in res.data else res.data)
        # password field never echoed under a 'password' key; only the documented one-time key
        payload = res.data.get("data", res.data)
        self.assertEqual(payload.get("temporary_password"), STRONG_PW)
        self.assertNotIn("password", payload.get("user", {}))

    def test_api_convert_duplicate_username_409(self):
        client = APIClient()
        client.force_authenticate(self.actor)
        User.objects.create_user(username="taken", email="t@x.com", password=STRONG_PW, role=self.student_role)
        res = client.post(
            CONVERT_URL.format(pk=self.lead.id),
            {"course_id": str(self.course.id), "batch_id": str(self.batch.id), "agreed_fee": "10000",
             "username": "taken", "password": STRONG_PW},
            format="json",
        )
        self.assertEqual(res.status_code, 409, res.data)
        self.assertFalse(User.objects.filter(email__iexact="asha@x.com").exists())

    def test_api_convert_weak_password_400(self):
        client = APIClient()
        client.force_authenticate(self.actor)
        res = client.post(
            CONVERT_URL.format(pk=self.lead.id),
            {"course_id": str(self.course.id), "batch_id": str(self.batch.id), "agreed_fee": "10000",
             "username": "asha.student", "password": "weak"},
            format="json",
        )
        self.assertEqual(res.status_code, 400, res.data)
        self.assertFalse(User.objects.filter(username="asha.student").exists())
