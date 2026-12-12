from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from accounts.services.auth_service import AuthService, DEMO_OTP


STRONG_PW = 'Sup3r!SecretPass'
NEW_STRONG_PW = 'CorrectHorseBatteryStaple!'


def make_user(username='asha', *, role=None, branch=None, **kwargs):
    return User.objects.create_user(
        username=username,
        email=kwargs.pop('email', f'{username}@x.com'),
        password=STRONG_PW,
        role=role,
        branch=branch,
        first_name=kwargs.pop('first_name', 'Asha'),
        last_name=kwargs.pop('last_name', 'Kumar'),
        **kwargs,
    )


class PasswordValidationReasonTests(APITestCase):
    def setUp(self):
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.branch = Branch.objects.create(code='BR', name='Branch', city='X', address='X', phone='1', email='b@x.com')
        self.user = make_user(role=self.student_role, branch=self.branch, must_change_password=True)
        self.client.force_authenticate(self.user)
        self.change_url = '/api/v1/accounts/auth/change-password/'

    def change(self, new_password, *, old_password=STRONG_PW, confirm_password=None, field='new_password'):
        return self.client.post(
            self.change_url,
            {
                'old_password': old_password,
                'new_password': new_password,
                'confirm_password': new_password if confirm_password is None else confirm_password,
            },
            format='json',
        )

    def assert_password_too_weak(self, res, *needles):
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['code'], 'password_too_weak', res.data)
        self.assertTrue(res.data['message'].strip())
        self.assertNotEqual(res.data['message'], 'That password does not meet the security requirements.')
        reasons = res.data['errors']['new_password']
        self.assertGreaterEqual(len(reasons), 1)
        rendered = '\n'.join(reasons)
        for needle in needles:
            self.assertIn(needle, rendered)
        return reasons

    def test_too_short_returns_exact_reason(self):
        res = self.change('abc')
        self.assert_password_too_weak(res, 'at least 8 characters')

    def test_too_similar_to_name_or_username_or_email_returns_exact_reason(self):
        for value in ('asha', 'AshaKumar', 'asha@x.com'):
            res = self.change(value, confirm_password=value)
            if res.status_code == 400 and res.data.get('code') == 'password_too_weak':
                self.assert_password_too_weak(res, 'too similar')
                return
        self.fail(f'No too-similar password_too_weak response: {res.data}')

    def test_common_password_returns_exact_reason(self):
        res = self.change('password')
        self.assert_password_too_weak(res, 'too common')

    def test_entirely_numeric_returns_exact_reason(self):
        res = self.change('12345678')
        self.assert_password_too_weak(res, 'entirely numeric')

    def test_multiple_simultaneous_failures_are_all_returned_without_password_echo(self):
        submitted = '123'
        res = self.change(submitted)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['code'], 'password_too_weak')
        reasons = res.data['errors']['new_password']
        rendered = '\n'.join(reasons)
        self.assertIn('at least 8 characters', rendered)
        self.assertIn('entirely numeric', rendered)
        self.assertNotIn(submitted, str(res.data))

    def test_incorrect_old_password_and_confirm_mismatch_and_unchanged_fields(self):
        res = self.change(NEW_STRONG_PW, old_password='not-my-current-password')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn('old_password', res.data['errors'])
        self.assertIn('incorrect_current_password', res.data['code'])

        res = self.change(NEW_STRONG_PW, confirm_password='DifferentStrongPassword!23')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn('confirm_password', res.data['errors'])

        res = self.change(STRONG_PW, confirm_password=STRONG_PW)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn('new_password', res.data['errors'])
        self.assertIn('different', '\n'.join(res.data['errors']['new_password']).lower())

    def test_valid_password_clears_must_change_password_and_password_not_logged(self):
        self.user.must_change_password = True
        self.user.save(update_fields=['must_change_password'])
        res = self.change(NEW_STRONG_PW)
        self.assertEqual(res.status_code, 200, res.data)
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertNotIn(NEW_STRONG_PW, str(res.data))

    @override_settings(DEBUG=True)
    def test_reset_password_returns_exact_validator_reasons_for_new_password(self):
        res = self.client.post(
            '/api/v1/accounts/auth/reset-password/',
            {
                'email_or_username': self.user.username,
                'otp': DEMO_OTP,
                'new_password': '123',
                'confirm_password': '123',
            },
            format='json',
        )
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['code'], 'password_too_weak', res.data)
        rendered = '\n'.join(res.data['errors']['new_password'])
        self.assertIn('at least 8 characters', rendered)
        self.assertIn('entirely numeric', rendered)
        self.assertNotIn('123', str(res.data))
        self.assertNotEqual(res.data['message'], 'That password does not meet the security requirements.')


class DirectPasswordPolicyTests(TestCase):
    def test_validate_password_strength_preserves_every_django_reason_and_code(self):
        user = make_user()
        try:
            AuthService.validate_password_strength('123', user=user)
        except Exception as exc:
            self.assertEqual(getattr(exc, 'code', None), 'password_too_weak')
            reasons = exc.field_errors['new_password']
            rendered = '\n'.join(reasons)
            self.assertIn('at least 8 characters', rendered)
            self.assertIn('entirely numeric', rendered)
            for reason in reasons:
                self.assertIn(reason, exc.message)
        else:
            self.fail('Expected ValidationFailed')
