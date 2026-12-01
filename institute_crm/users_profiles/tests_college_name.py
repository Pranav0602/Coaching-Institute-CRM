"""College Name field: migration-safe default, API read/PATCH, admission, edit."""
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Branch, Role, User
from users_profiles.models import StudentProfile


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class CollegeNameTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.branch = make_branch('A')
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.student_user = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student_user, reg_no='R1')
        self.client.force_authenticate(self.reception)

    def test_existing_records_default_blank(self):
        # safe default for existing records
        self.assertEqual(StudentProfile.objects.get(pk='R1').college_name, '')
        data = self.client.get(f'/api/v1/profiles/students/R1/').data
        self.assertEqual(data['college_name'], '')

    def test_college_name_in_api_response_and_patchable(self):
        res = self.client.patch('/api/v1/profiles/students/R1/', {'college_name': 'MIT'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['college_name'], 'MIT')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.college_name, 'MIT')

    def test_blank_round_trips_cleanly(self):
        self.client.patch('/api/v1/profiles/students/R1/', {'college_name': 'X'}, format='json')
        res = self.client.patch('/api/v1/profiles/students/R1/', {'college_name': ''}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['college_name'], '')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.college_name, '')

    def test_omitted_field_unchanged(self):
        self.client.patch('/api/v1/profiles/students/R1/', {'college_name': 'Stanford'}, format='json')
        res = self.client.patch('/api/v1/profiles/students/R1/', {'address': 'somewhere'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.college_name, 'Stanford')

    def test_null_clears_to_blank(self):
        self.client.patch('/api/v1/profiles/students/R1/', {'college_name': 'X'}, format='json')
        res = self.client.patch('/api/v1/profiles/students/R1/', {'college_name': None}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['college_name'], '')

    def test_student_cannot_edit_college_name(self):
        self.client.force_authenticate(self.student_user)
        res = self.client.patch('/api/v1/profiles/students/R1/', {'college_name': 'Hacked'}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_admission_accepts_college_name(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'A', 'email': 'a@x.com', 'college_name': 'IIT', 'branch': str(self.branch.pk),
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['student_profile']['college_name'], 'IIT')
        prof = StudentProfile.objects.get(reg_no=res.data['student_profile']['reg_no'])
        self.assertEqual(prof.college_name, 'IIT')

    def test_admission_blank_college_name_ok(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'B', 'email': 'b@x.com', 'college_name': '', 'branch': str(self.branch.pk),
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['student_profile']['college_name'], '')

    def test_admission_omitted_college_name_ok(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'C', 'email': 'c@x.com', 'branch': str(self.branch.pk),
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['student_profile']['college_name'], '')
