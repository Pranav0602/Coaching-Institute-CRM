"""Editable completed/pending/ongoing enrolments (profile staff; transaction; history)."""
from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AuditLog, Branch, Role, User
from academics.models import Batch, Course, CourseEnrolment
from users_profiles.models import StudentProfile


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class EnrolmentEditTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.branch = make_branch('A')
        self.other = make_branch('B')
        self.course = Course.objects.create(code='C', title='Course', total_fee=100)
        self.other_course = Course.objects.create(code='D', title='Other', total_fee=100)
        self.today = date.today()
        self.batch1 = Batch.objects.create(course=self.course, branch=self.branch, code='B1', name='B1', start_date=self.today, end_date=self.today + timedelta(days=60), max_capacity=40)
        self.batch2 = Batch.objects.create(course=self.course, branch=self.branch, code='B2', name='B2', start_date=self.today, end_date=self.today + timedelta(days=60), max_capacity=40)
        self.batch_other_course = Batch.objects.create(course=self.other_course, branch=self.branch, code='BD', name='BD', start_date=self.today, end_date=self.today + timedelta(days=60))
        self.batch_other_branch = Batch.objects.create(course=self.course, branch=self.other, code='BB', name='BB', start_date=self.today, end_date=self.today + timedelta(days=60))
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.student_user = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student_user, reg_no='R1', course=self.course)
        self.client.force_authenticate(self.reception)

    def _edit(self, enrolment, payload, actor=None):
        if actor is not None:
            self.client.force_authenticate(actor)
        return self.client.post(
            f'/api/v1/profiles/students/R1/enrolments/{enrolment.pk}/edit/', payload, format='json',
        )

    def _url(self, enrolment):
        return f'/api/v1/profiles/students/R1/enrolments/{enrolment.pk}/edit/'

    def test_change_status_pending_to_active_to_completed(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='PENDING')
        # PENDING -> ACTIVE
        res = self._edit(e, {'status': 'ACTIVE'})
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'ACTIVE')
        self.assertEqual(res.data['ongoing_batch']['enrolment_id'], str(e.pk))
        self.profile.refresh_from_db(); self.assertEqual(self.profile.batch_id, self.batch1.pk)
        # ACTIVE -> COMPLETED
        res = self._edit(e, {'status': 'COMPLETED'})
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'COMPLETED')
        self.assertIsNone(res.data['ongoing_batch'])
        self.assertTrue(any(b['enrolment_id'] == str(e.pk) for b in res.data['completed_batches']))
        # COMPLETED -> PENDING (full movement among three states)
        res = self._edit(e, {'status': 'PENDING'})
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'PENDING')
        self.assertTrue(any(b['enrolment_id'] == str(e.pk) for b in res.data['pending_batches']))

    def test_completed_to_active_reactivation(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='COMPLETED')
        res = self._edit(e, {'status': 'ACTIVE'})
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'ACTIVE')
        self.assertIsNotNone(res.data['ongoing_batch'])

    def test_correct_batch_transfers_with_history(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        self.profile.batch = self.batch1; self.profile.save()
        res = self._edit(e, {'batch': str(self.batch2.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        # old preserved (DROPPED), new created
        self.assertTrue(CourseEnrolment.objects.filter(pk=e.pk, batch=self.batch1, status='DROPPED', is_deleted=False).exists())
        new = CourseEnrolment.objects.filter(student=self.student_user, batch=self.batch2, status='ACTIVE', is_deleted=False).first()
        self.assertIsNotNone(new)
        self.profile.refresh_from_db(); self.assertEqual(self.profile.batch_id, self.batch2.pk)
        self.assertEqual(res.data['ongoing_batch']['id'], str(self.batch2.pk))
        # no hard delete
        self.assertEqual(CourseEnrolment.objects.filter(student=self.student_user).count(), 2)

    def test_batch_change_preserves_status_and_validates(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='COMPLETED')
        # transfer completed enrolment's batch; history preserved
        res = self._edit(e, {'batch': str(self.batch2.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(CourseEnrolment.objects.filter(pk=e.pk, status='DROPPED').exists())
        self.assertTrue(CourseEnrolment.objects.filter(batch=self.batch2, status='COMPLETED').exists())

    def test_correct_completed_batch(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='COMPLETED')
        res = self._edit(e, {'batch': str(self.batch2.pk), 'status': 'COMPLETED'})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(any(b['id'] == str(self.batch2.pk) for b in res.data['completed_batches']))

    def test_dropped_not_set_and_not_editable(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        # can't set DROPPED via this endpoint
        res = self._edit(e, {'status': 'DROPPED'})
        self.assertEqual(res.status_code, 400, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'ACTIVE')
        # dropped enrolment can't be edited
        e.status = 'DROPPED'; e.save()
        res = self._edit(e, {'status': 'ACTIVE'})
        self.assertEqual(res.status_code, 409, res.data)

    def test_invalid_status_rejected(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._edit(e, {'status': 'NONSENSE'})
        self.assertEqual(res.status_code, 400, res.data)

    def test_cross_course_rejected(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._edit(e, {'batch': str(self.batch_other_course.pk)})
        self.assertEqual(res.status_code, 400, res.data)

    def test_cross_branch_batch_rejected(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._edit(e, {'batch': str(self.batch_other_branch.pk)})
        self.assertIn(res.status_code, (400, 403), res.data)

    def test_inactive_batch_rejected(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        self.batch2.is_deleted = True; self.batch2.save()
        res = self._edit(e, {'batch': str(self.batch2.pk)})
        self.assertEqual(res.status_code, 400, res.data)

    def test_capacity_enforced(self):
        # fill batch2 (1 seat)
        self.batch2.max_capacity = 1; self.batch2.save()
        other = User.objects.create_user(username='x', password='pw', role=self.student_role, branch=self.branch)
        CourseEnrolment.objects.create(student=other, course=self.course, batch=self.batch2, status='ACTIVE')
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._edit(e, {'batch': str(self.batch2.pk)})
        self.assertEqual(res.status_code, 409, res.data)

    def test_duplicate_live_enrolment_rejected(self):
        e1 = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='COMPLETED')
        # create a live enrolment in batch2 (course C). editing completed e1 -> ACTIVE would conflict
        CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch2, status='ACTIVE')
        res = self._edit(e1, {'status': 'ACTIVE'})
        self.assertEqual(res.status_code, 409, res.data)

    def test_permissions(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        # teacher cannot edit
        teacher = User.objects.create_user(username='t', password='pw', role=self.teacher_role, branch=self.branch)
        res = self._edit(e, {'status': 'COMPLETED'}, actor=teacher)
        self.assertEqual(res.status_code, 403, res.data)
        # student cannot edit
        res = self._edit(e, {'status': 'COMPLETED'}, actor=self.student_user)
        self.assertEqual(res.status_code, 403, res.data)
        # cross-branch staff cannot
        other_rec = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other)
        res = self._edit(e, {'status': 'COMPLETED'}, actor=other_rec)
        self.assertIn(res.status_code, (403, 404), res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'ACTIVE')

    def test_cannot_write_computed_groups_or_batch_directly(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        # computed group fields ignored; not applied
        res = self._edit(e, {'completed_batches': [], 'ongoing_batch': None, 'pending_batches': []})
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db(); self.assertEqual(e.status, 'ACTIVE')
        self.assertEqual(e.batch_id, self.batch1.pk)

    def test_audit_recorded(self):
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        self._edit(e, {'status': 'COMPLETED'})
        log = AuditLog.objects.filter(model_name='CourseEnrolment').order_by('-timestamp').first()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor, self.reception)
        self.assertIsNotNone(log.timestamp)

    def test_existing_students_editable(self):
        # student registered before feature; plain row; no extra metadata
        e = CourseEnrolment.objects.create(student=self.student_user, course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._edit(e, {'status': 'COMPLETED', 'batch': str(self.batch1.pk)})
        self.assertEqual(res.status_code, 200, res.data)

    def test_unknown_enrolment_404(self):
        import uuid
        res = self.client.post(
            f'/api/v1/profiles/students/R1/enrolments/{uuid.uuid4()}/edit/', {'status': 'COMPLETED'}, format='json',
        )
        self.assertEqual(res.status_code, 404, res.data)
