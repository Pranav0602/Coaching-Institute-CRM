"""Batch grouping + reassignment tests.

Deterministic groups; reassignment preserves history; rejects invalid
cross-branch/course assignments; permission boundaries.
"""
from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from academics.models import Batch, Course, CourseEnrolment
from accounts.models import Branch, Role, User
from users_profiles.models import StudentProfile
from users_profiles.serializers import StudentProfileSerializer
from users_profiles.services.batch_grouping import batch_groups


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class BatchGroupingTests(TestCase):
    def setUp(self):
        self.role_student = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.branch = make_branch('A')
        self.course = Course.objects.create(code='C', title='Course', total_fee=100)
        self.student = User.objects.create_user(username='s', password='pw', role=self.role_student, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student, reg_no='R1', course=self.course)

        self.today = date.today()
        self.batch_done = Batch.objects.create(course=self.course, branch=self.branch, code='DONE', name='Done', start_date=self.today - timedelta(days=60), end_date=self.today - timedelta(days=10))
        self.batch_now = Batch.objects.create(course=self.course, branch=self.branch, code='NOW', name='Now', start_date=self.today - timedelta(days=5), end_date=self.today + timedelta(days=55))
        self.batch_future = Batch.objects.create(course=self.course, branch=self.branch, code='FUT', name='Future', start_date=self.today + timedelta(days=30), end_date=self.today + timedelta(days=90))
        self.batch_dropped = Batch.objects.create(course=self.course, branch=self.branch, code='DRP', name='Dropped', start_date=self.today, end_date=self.today + timedelta(days=30))

    def test_groups_completed_pending_ongoing_and_excludes_dropped(self):
        CourseEnrolment.objects.create(student=self.student, course=self.course, batch=self.batch_done, status='COMPLETED')
        CourseEnrolment.objects.create(student=self.student, course=self.course, batch=self.batch_future, status='PENDING')
        # can't have two live same-course; make dropped + ongoing distinct... ongoing separate course
        other_course = Course.objects.create(code='C2', title='Course2', total_fee=100)
        other_batch = Batch.objects.create(course=other_course, branch=self.branch, code='OB', name='OB', start_date=self.today, end_date=self.today + timedelta(days=30))
        CourseEnrolment.objects.create(student=self.student, course=other_course, batch=other_batch, status='ACTIVE')
        CourseEnrolment.objects.create(student=self.student, course=self.course, batch=self.batch_dropped, status='DROPPED')

        groups = batch_groups(self.profile)
        self.assertEqual([b['code'] for b in groups['completed_batches']], ['DONE'])
        self.assertEqual([b['code'] for b in groups['pending_batches']], ['FUT'])
        self.assertIsNotNone(groups['ongoing_batch'])
        self.assertEqual(groups['ongoing_batch']['code'], 'OB')
        # useful identifiers
        self.assertIn('course_title', groups['completed_batches'][0])
        self.assertIn('start_date', groups['pending_batches'][0])
        self.assertIn('end_date', groups['pending_batches'][0])
        # dropped never appears
        all_codes = {b['code'] for g in ('completed_batches', 'pending_batches') for b in groups[g]}
        all_codes.add(groups['ongoing_batch']['code'] if groups['ongoing_batch'] else None)
        self.assertNotIn('DRP', all_codes)

    def test_empty_groups_when_nothing(self):
        groups = batch_groups(self.profile)
        self.assertEqual(groups['completed_batches'], [])
        self.assertEqual(groups['pending_batches'], [])
        self.assertIsNone(groups['ongoing_batch'])

    def test_completion_not_inferred_from_dates(self):
        # a COMPLETED status is required; a past-dated ACTIVE batch is ongoing, not completed
        CourseEnrolment.objects.create(student=self.student, course=self.course, batch=self.batch_done, status='ACTIVE')
        groups = batch_groups(self.profile)
        self.assertEqual(groups['completed_batches'], [])
        self.assertEqual(groups['ongoing_batch']['code'], 'DONE')

    def test_serializer_exposes_group_fields(self):
        data = StudentProfileSerializer(self.profile).data
        for key in ('completed_batches', 'pending_batches', 'ongoing_batch'):
            self.assertIn(key, data)


class BatchReassignmentTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        self.branch = make_branch('A')
        self.other = make_branch('B')
        self.course = Course.objects.create(code='C', title='Course', total_fee=100)
        self.other_course = Course.objects.create(code='D', title='Other', total_fee=100)
        self.today = date.today()
        self.batch1 = Batch.objects.create(course=self.course, branch=self.branch, code='B1', name='B1', start_date=self.today, end_date=self.today + timedelta(days=60), max_capacity=40)
        self.batch2 = Batch.objects.create(course=self.course, branch=self.branch, code='B2', name='B2', start_date=self.today, end_date=self.today + timedelta(days=60), max_capacity=40)
        self.batch_other_course = Batch.objects.create(course=self.other_course, branch=self.branch, code='BD', name='BD', start_date=self.today, end_date=self.today + timedelta(days=60))
        self.batch_other_branch = Batch.objects.create(course=self.course, branch=self.other, code='BB', name='BB', start_date=self.today, end_date=self.today + timedelta(days=60))
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.student_user = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student_user, reg_no='R1', course=self.course)
        self.client.force_authenticate(self.reception)

    def _assign(self, batch, actor=None):
        self.client.force_authenticate(actor or self.reception)
        return self.client.post(f'/api/v1/profiles/students/{self.profile.pk}/assign-batch/', {'batch': str(batch.pk)}, format='json')

    def test_assign_then_change_batch_preserves_history(self):
        res = self._assign(self.batch1)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(CourseEnrolment.objects.filter(student=self.student_user, status='ACTIVE').count(), 1)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.batch_id, self.batch1.pk)

        res = self._assign(self.batch2)
        self.assertEqual(res.status_code, 200, res.data)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.batch_id, self.batch2.pk)  # synced current batch

        live = CourseEnrolment.objects.filter(student=self.student_user, is_deleted=False)
        self.assertEqual(live.filter(status='ACTIVE').count(), 1)
        self.assertEqual(live.filter(status='ACTIVE').first().batch, self.batch2)
        # prior batch record preserved (not overwritten); closed, not deleted
        self.assertTrue(CourseEnrolment.objects.filter(student=self.student_user, batch=self.batch1, status='DROPPED').exists())
        self.assertGreaterEqual(CourseEnrolment.objects.filter(student=self.student_user, batch=self.batch1).count(), 1)

    def test_assigned_student_ongoing_batch_updates(self):
        self._assign(self.batch1)
        res = self.client.get(f'/api/v1/profiles/students/{self.profile.pk}/')
        self.assertEqual(res.data['ongoing_batch']['code'], 'B1')

    def test_reject_cross_branch(self):
        res = self._assign(self.batch_other_branch)
        self.assertEqual(res.status_code, 400, res.data)

    def test_reject_course_mismatch(self):
        res = self._assign(self.batch_other_course)
        self.assertEqual(res.status_code, 400, res.data)

    def test_reject_inactive_batch(self):
        self.batch2.is_deleted = True
        self.batch2.save()
        res = self._assign(self.batch2)
        self.assertEqual(res.status_code, 400, res.data)

    def test_reject_duplicate_same_batch(self):
        self._assign(self.batch1)
        res = self._assign(self.batch1)
        self.assertEqual(res.status_code, 409, res.data)

    def test_unauthorized_role_cannot_reassign(self):
        teacher = User.objects.create_user(username='t', password='pw', role=self.teacher_role, branch=self.branch)
        res = self._assign(self.batch1, actor=teacher)
        self.assertEqual(res.status_code, 403, res.data)

    def test_cross_branch_actor_cannot_reassign(self):
        other_reception = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other)
        res = self._assign(self.batch1, actor=other_reception)
        self.assertIn(res.status_code, (403, 404), res.data)

    def test_capacity_enforced(self):
        self.batch1.max_capacity = 1
        self.batch1.save()
        CourseEnrolment.objects.create(student=User.objects.create_user(username='x', password='pw', role=self.student_role, branch=self.branch), course=self.course, batch=self.batch1, status='ACTIVE')
        res = self._assign(self.batch1)
        self.assertEqual(res.status_code, 409, res.data)
