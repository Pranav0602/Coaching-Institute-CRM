from django.contrib.auth.validators import UnicodeUsernameValidator
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from accounts.services.auth_service import AuthService, DEMO_OTP
from accounts.services.user_service import UserService, _generate_student_username
from accounts.services.welcome_email import WelcomeEmailContext, render_welcome_text
from institute_crm.exceptions import ConflictError, ValidationFailed


STRONG_PW = "Sup3r!SecretPass"
_USERNAME_VALIDATOR = UnicodeUsernameValidator()


class StudentUsernameGenerationTests(TestCase):
    def test_studentname_at_regno_with_slash_whitespace_and_case_insensitive_collision(self):
        generated = _generate_student_username(
            first_name="Asha Kumar", last_name="", reg_no="ENR/BR/2026/XXXXX",
        )
        self.assertEqual(generated, "Asha_Kumar@ENR_BR_2026_XXXXX")
        _USERNAME_VALIDATOR(generated)
        self.assertLessEqual(len(generated), 150)

        User.objects.create_user(username=generated.lower(), email="taken@x.com", password=STRONG_PW)
        collision = _generate_student_username(
            first_name="Asha Kumar", last_name="", reg_no="ENR/BR/2026/XXXXX",
        )
        self.assertEqual(collision, "Asha_Kumar2@ENR_BR_2026_XXXXX")
        _USERNAME_VALIDATOR(collision)
        self.assertNotEqual(collision.lower(), generated.lower())

    def test_unsupported_components_are_replaced_and_max_length_is_respected(self):
        generated = _generate_student_username(
            first_name="  Asha\t Kumar / Staff  ", last_name="Sales & Support", reg_no="ENR/BR/2026/XXXXX",
        )
        self.assertTrue(generated.startswith("Asha_Kumar_Staff_Sales_Support@"), generated)
        _USERNAME_VALIDATOR(generated)
        self.assertNotIn("/", generated)
        self.assertNotIn(" ", generated)

        long_name = _generate_student_username(
            first_name="A" * 300, last_name="B", reg_no="ENR/BR/2026/XXXXX",
        )
        self.assertLessEqual(len(long_name), 150)
        _USERNAME_VALIDATOR(long_name)
        self.assertTrue(long_name.endswith("@ENR_BR_2026_XXXXX"))

    def test_custom_username_validation_and_default_option_in_create_student(self):
        branch = Branch.objects.create(code="BR", name="Branch", city="X", address="X", phone="1", email="b@x.com")
        Role.objects.get_or_create(code=Role.STUDENT, defaults={"name": "Student"})
        reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={"name": "Receptionist"})[0]
        actor = User.objects.create_user(username="rec", password=STRONG_PW, role=reception_role, branch=branch)

        created = UserService.create_student(
            actor=actor,
            data={
                "first_name": "Asha Kumar", "last_name": "", "email": "asha@x.com",
                "branch": branch, "reg_no": "ENR/BR/2026/XXXXX",
                "username_mode": "default", "username": "",
            },
            send_welcome_email=False,
        )
        self.assertEqual(created["user"].username, "Asha_Kumar@ENR_BR_2026_XXXXX")

        for bad in ("bad name", "name/with/slash", "x" * 151):
            with self.assertRaises(ValidationFailed, msg=bad):
                UserService.create_student(
                    actor=actor,
                    data={
                        "first_name": "Other", "email": f"other-{len(bad)}@x.com", "branch": branch,
                        "username_mode": "custom", "username": bad,
                    },
                    send_welcome_email=False,
                )

        with self.assertRaises(ValidationFailed):
            UserService.create_student(
                actor=actor,
                data={
                    "first_name": "Other", "email": "other@x.com", "branch": branch,
                    "username_mode": "custom", "username": "   ",
                },
                send_welcome_email=False,
            )

        User.objects.create_user(username="studentname@Regno", email="taken@x.com", password=STRONG_PW)
        with self.assertRaises(ConflictError) as ctx:
            UserService.create_student(
                actor=actor,
                data={
                    "first_name": "Another", "email": "another@x.com", "branch": branch,
                    "username_mode": "custom", "username": "STUDENTNAME@regno",
                },
                send_welcome_email=False,
            )
        self.assertEqual(ctx.exception.code, "username_taken")
        self.assertIn("username", ctx.exception.field_errors)


class StudentAtUsernameAuthAndEmailTests(TestCase):
    @override_settings(DEBUG=True)
    def test_login_password_reset_and_welcome_for_at_username(self):
        username = "studentname@Regno"
        user = User.objects.create_user(username=username, email="student@x.com", password=STRONG_PW)
        user.full_clean(exclude={"email", "password"})

        self.assertEqual(AuthService._authenticate(username="STUDENTNAME@regno", password=STRONG_PW), user)
        self.assertEqual(AuthService._find_by_identifier("studentname@regno"), user)
        self.assertEqual(AuthService._find_by_identifier("STUDENTNAME@REGNO"), user)

        tokens = AuthService.issue_tokens(user)
        self.assertIn("access", tokens)

        reset_request = AuthService.request_password_reset(email_or_username=username)
        self.assertTrue(reset_request["message"])

        new_password = "N3w!SecurePassphrase"
        AuthService.reset_password(
            email_or_username=username, otp=DEMO_OTP, new_password=new_password,
        )
        self.assertTrue(AuthService._authenticate(username=username, password=new_password))
        self.assertIsNone(AuthService._authenticate(username=username, password=STRONG_PW))

    def test_welcome_email_displays_exact_at_username(self):
        ctx = WelcomeEmailContext(
            student_name="Asha Kumar",
            reg_no="ENR_BR_2026_XXXXX",
            username="Asha_Kumar@ENR_BR_2026_XXXXX",
            temporary_password="Secret@12345",
            portal_url="http://localhost:5173",
        )
        text = render_welcome_text(ctx, institute_name="Institute")
        self.assertIn("Username: Asha_Kumar@ENR_BR_2026_XXXXX", text)
        self.assertIn("Registration ID: ENR_BR_2026_XXXXX", text)


class CustomUsernameSerializerTests(APITestCase):
    def test_custom_username_mode_requires_non_empty_valid_username(self):
        branch = Branch.objects.create(code="BR", name="Branch", city="X", address="X", phone="1", email="b@x.com")
        Role.objects.get_or_create(code=Role.STUDENT, defaults={"name": "Student"})
        reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={"name": "Receptionist"})[0]
        actor = User.objects.create_user(username="rec_api", password=STRONG_PW, role=reception_role, branch=branch)
        self.client.force_authenticate(actor)

        base = {"first_name": "Asha", "email": "asha-api@x.com", "branch": str(branch.pk), "username_mode": "custom"}
        for username in ("", "   ", "bad name", "name/with/slash"):
            res = self.client.post(
                "/api/v1/accounts/users/create-student/",
                {**base, "username": username, "email": f"asha-{len(username)}@x.com"},
                format="json",
            )
            self.assertEqual(res.status_code, 400, res.data)
            if username.strip():
                errors = res.data.get("errors", {})
                self.assertIn("username", errors)
