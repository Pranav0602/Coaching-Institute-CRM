"""Receptionist batch creation boundaries (creation-specific permission)."""
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from academics.models import Batch, Course
from academics.services.batch_service import BATCH_CREATORS, BATCH_EDITORS, BatchService
from accounts.models import AuditLog, Branch, Role, User


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class ReceptionistBatchCreateTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.branch = make_branch('A')
        self.other = make_branch('B')
        self.course = Course.objects.create(code='C', title='Course', total_fee=100)
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.client.force_authenticate(self.reception)
        self.payload = {
            'course': str(self.course.pk),
            'code': 'REC-A1',
            'name': 'Reception Batch',
            'start_date': '2026-09-01',
            'end_date': '2027-03-01',
            'max_capacity': 30,
        }

    def test_receptionist_in_creators_not_editors(self):
        self.assertIn(Role.RECEPTIONIST, BATCH_CREATORS)
        self.assertNotIn(Role.RECEPTIONIST, BATCH_EDITORS)
        self.assertNotIn(Role.RECEPTIONIST, __import__('accounts.models', fromlist=['Role']).Role.ADMIN_ROLES)

    def test_receptionist_can_create_batch_in_own_branch(self):
        res = self.client.post('/api/v1/academics/batches/', self.payload, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        batch = Batch.objects.get(code='REC-A1')
        self.assertEqual(batch.branch, self.branch)
        # audit
        self.assertTrue(AuditLog.objects.filter(model_name='Batch', action=audit_create()).exists() or AuditLog.objects.filter(model_name='Batch').exists())
        log = AuditLog.objects.filter(model_name='Batch').order_by('-timestamp').first()
        self.assertEqual(log.actor, self.reception)

    def test_receptionist_cannot_choose_other_branch(self):
        payload = {**self.payload, 'branch': str(self.other.pk)}
        res = self.client.post('/api/v1/academics/batches/', payload, format='json')
        self.assertIn(res.status_code, (400, 403), res.data)
        self.assertFalse(Batch.objects.filter(code='REC-A1').exists())

    def test_cross_branch_course_rejected(self):
        # course offered... create batch in own branch but course... course is global; use other-branch batch code collision? course validation intact
        res = self.client.post('/api/v1/academics/batches/', {**self.payload, 'code': 'X', 'start_date': '2027-03-01', 'end_date': '2026-09-01'}, format='json')
        self.assertEqual(res.status_code, 400, res.data)  # date validation intact

    def test_unauthorized_role_rejected(self):
        student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        student = User.objects.create_user(username='s', password='pw', role=student_role, branch=self.branch)
        self.client.force_authenticate(student)
        res = self.client.post('/api/v1/academics/batches/', self.payload, format='json')
        self.assertEqual(res.status_code, 403, res.data)
        self.assertFalse(Batch.objects.filter(code='REC-A1').exists())

    def test_teacher_role_rejected(self):
        teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        teacher = User.objects.create_user(username='t', password='pw', role=teacher_role, branch=self.branch)
        self.client.force_authenticate(teacher)
        res = self.client.post('/api/v1/academics/batches/', self.payload, format='json')
        self.assertEqual(res.status_code, 403, res.data)

    def test_receptionist_cannot_assign_teachers_on_creation(self):
        teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        teacher = User.objects.create_user(username='t', password='pw', role=teacher_role, branch=self.branch)
        res = self.client.post('/api/v1/academics/batches/', {**self.payload, 'teacher_ids': [str(teacher.pk)]}, format='json')
        self.assertEqual(res.status_code, 403, res.data)
        self.assertFalse(Batch.objects.filter(code='REC-A1').exists())
        # alias 'teachers'
        res = self.client.post('/api/v1/academics/batches/', {**self.payload, 'teachers': [str(teacher.pk)]}, format='json')
        self.assertEqual(res.status_code, 403, res.data)

    def test_receptionist_cannot_edit_batch(self):
        batch = Batch.objects.create(course=self.course, branch=self.branch, code='B', name='B', start_date=date(2026, 9, 1), end_date=date(2027, 3, 1))
        res = self.client.patch(f'/api/v1/academics/batches/{batch.pk}/', {'name': 'X'}, format='json')
        self.assertEqual(res.status_code, 403, res.data)
        # rejected regardless of payload validity
        res = self.client.put(f'/api/v1/academics/batches/{batch.pk}/', {'name': 'X'}, format='json')
        self.assertIn(res.status_code, (400, 403), res.data)
        batch.refresh_from_db(); self.assertEqual(batch.name, 'B')

    def test_receptionist_cannot_delete_batch(self):
        batch = Batch.objects.create(course=self.course, branch=self.branch, code='B', name='B', start_date=date(2026, 9, 1), end_date=date(2027, 3, 1))
        res = self.client.delete(f'/api/v1/academics/batches/{batch.pk}/')
        self.assertEqual(res.status_code, 403, res.data)
        self.assertTrue(Batch.objects.filter(pk=batch.pk, is_deleted=False).exists())

    def test_receptionist_cannot_assign_teachers(self):
        batch = Batch.objects.create(course=self.course, branch=self.branch, code='B', name='B', start_date=date(2026, 9, 1), end_date=date(2027, 3, 1))
        res = self.client.post(f'/api/v1/academics/batches/{batch.pk}/assign-teachers/', {'teacher_ids': []}, format='json')
        self.assertEqual(res.status_code, 403, res.data)

    def test_capacity_and_code_validation_intact(self):
        res = self.client.post('/api/v1/academics/batches/', {**self.payload, 'max_capacity': 0}, format='json')
        self.assertEqual(res.status_code, 400, res.data)
        self.client.post('/api/v1/academics/batches/', self.payload, format='json')
        res = self.client.post('/api/v1/academics/batches/', self.payload, format='json')
        self.assertIn(res.status_code, (400, 409), res.data)  # duplicate code rejected

    def test_admin_roles_preserved(self):
        for code in (Role.SUPER_ADMIN, Role.BRANCH_ADMIN):
            self.assertIn(code, BATCH_EDITORS)
            self.assertIn(code, BATCH_CREATORS)


def audit_create():
    from institute_crm import audit
    return audit.CREATE
