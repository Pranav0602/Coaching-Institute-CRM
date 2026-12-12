from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from users_profiles.models import StudentProfile


class StudentOwnProfileOnlyTests(APITestCase):
    def setUp(self):
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.branch = Branch.objects.create(code='BR', name='Branch', city='X', address='X', phone='1', email='b@x.com')
        self.student = User.objects.create_user(username='asha', email='asha@x.com', password='pw', role=self.student_role, branch=self.branch)
        self.other = User.objects.create_user(username='other', password='pw', role=self.student_role, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student, reg_no='ENR/BR/2026/00001', agreed_fee=1000)
        self.other_profile = StudentProfile.objects.create(user=self.other, reg_no='ENR/BR/2026/00002', agreed_fee=9999)
        self.client.force_authenticate(self.student)

    def test_student_list_contains_only_own_real_profile_and_detail_cannot_read_other(self):
        res = self.client.get('/api/v1/profiles/students/')
        self.assertEqual(res.status_code, 200, res.data)
        body = res.data.get('data', res.data) if isinstance(res.data, dict) else res.data
        results = body.get('results', body) if isinstance(body, dict) else body
        reg_numbers = {item['reg_no'] for item in results}
        self.assertEqual(reg_numbers, {self.profile.reg_no})
        rendered = str(res.data)
        self.assertNotIn(self.other_profile.reg_no, rendered)
        self.assertNotIn(str(self.other.pk), rendered)

        own_detail = self.client.get(reverse('student-profile-detail', args=[self.profile.pk]))
        self.assertEqual(own_detail.status_code, 200, own_detail.data)
        other_detail = self.client.get(reverse('student-profile-detail', args=[self.other_profile.pk]))
        self.assertIn(other_detail.status_code, (403, 404))

    def test_student_cannot_edit_own_academic_or_fee_fields_or_other_profiles(self):
        res = self.client.patch(
            reverse('student-profile-detail', args=[self.profile.pk]),
            {'agreed_fee': 1, 'reg_no': 'HACK', 'batch': None},
            format='json',
        )
        self.assertEqual(res.status_code, 403)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.agreed_fee, 1000)
        self.assertEqual(self.profile.reg_no, 'ENR/BR/2026/00001')

        other = self.client.patch(
            reverse('student-profile-detail', args=[self.other_profile.pk]),
            {'address': 'HACK'},
            format='json',
        )
        self.assertIn(other.status_code, (403, 404))
        self.other_profile.refresh_from_db()
        self.assertNotEqual(self.other_profile.address, 'HACK')

    def test_self_service_profile_only_accepts_allowed_own_fields(self):
        res = self.client.patch(
            '/api/v1/accounts/auth/profile/',
            {'first_name': 'Asha', 'email': 'asha@x.com', 'role': 'SUPER_ADMIN', 'branch': str(self.branch.pk)},
            format='json',
        )
        self.assertIn(res.status_code, (200, 400), res.data)
        self.student.refresh_from_db()
        self.assertEqual(self.student.role_code, Role.STUDENT)

        allowed = self.client.patch(
            '/api/v1/accounts/auth/profile/',
            {'first_name': 'Asha', 'email': 'asha@x.com'},
            format='json',
        )
        self.assertEqual(allowed.status_code, 200, allowed.data)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, 'Asha')
        self.assertEqual(self.student.role_code, Role.STUDENT)
        self.assertEqual(self.student.branch_id, self.branch.pk)
