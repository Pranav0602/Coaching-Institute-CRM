"""SuperAdmin branch_id scoping across courses, staff, students, finance, RAG."""
from datetime import date

from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from academics.models import Batch, Course, CourseEnrolment, TeacherAssignment
from finance.models import Installment
from users_profiles.models import StudentProfile


def _branch(code):
    return Branch.objects.create(code=code, name=code, city='X', address='A', phone='1', email=f'{code}@x.com')


class BranchScopingSetup(APITestCase):
    def setUp(self):
        self.super_role = Role.objects.get_or_create(code=Role.SUPER_ADMIN, defaults={'name': 'Super Admin'})[0]
        self.teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.admin = User.objects.create_user(username='super', password='pw', role=self.super_role)
        self.client.force_authenticate(self.admin)

        self.branch_a = _branch('A')
        self.branch_b = _branch('B')

        self.course_a = Course.objects.create(code='CA', title='Course A', duration_months=6, total_fee=1000)
        self.course_b = Course.objects.create(code='CB', title='Course B', duration_months=6, total_fee=1000)

        self.batch_a = Batch.objects.create(
            course=self.course_a, branch=self.branch_a, code='BA', name='Batch A',
            start_date=date(2026, 1, 1), end_date=date(2026, 6, 1),
        )
        self.batch_b = Batch.objects.create(
            course=self.course_b, branch=self.branch_b, code='BB', name='Batch B',
            start_date=date(2026, 1, 1), end_date=date(2026, 6, 1),
        )

        # students
        self.stu_a = User.objects.create_user(username='stu_a', password='pw', role=self.student_role, branch=self.branch_a)
        StudentProfile.objects.create(user=self.stu_a, reg_no='RA', agreed_fee=1000)
        self.stu_b = User.objects.create_user(username='stu_b', password='pw', role=self.student_role, branch=self.branch_b)
        StudentProfile.objects.create(user=self.stu_b, reg_no='RB', agreed_fee=1000)

        # teachers
        self.tch_a = User.objects.create_user(username='tch_a', password='pw', role=self.teacher_role, branch=self.branch_a)
        self.tch_b = User.objects.create_user(username='tch_b', password='pw', role=self.teacher_role, branch=self.branch_b)

    def _course_ids(self, url, **params):
        res = self.client.get(url, params)
        self.assertEqual(res.status_code, 200, res.data)
        raw = res.data
        body = raw.get('data', raw) if isinstance(raw, dict) else raw
        rows = body.get('results', body) if isinstance(body, dict) else body
        return {str(r.get('id') or r.get('pk')) for r in rows}


class CourseBranchScopingTests(BranchScopingSetup):
    def test_course_with_only_enrolment_in_branch_matches(self):
        # course has NO batch in branch A, only a CourseEnrolment whose batch is in A
        course = Course.objects.create(code='CE', title='Enrolment Course', duration_months=6, total_fee=1000)
        CourseEnrolment.objects.create(student=self.stu_a, course=course, batch=self.batch_a, status='ACTIVE')
        ids = self._course_ids('/api/v1/academics/courses/', branch_id=str(self.branch_a.pk))
        self.assertIn(str(course.pk), ids)

    def test_course_with_direct_student_in_branch_matches(self):
        course = Course.objects.create(code='CD', title='Direct Course', duration_months=6, total_fee=1000)
        u = User.objects.create_user(username='stu_direct', password='pw', role=self.student_role, branch=self.branch_a)
        StudentProfile.objects.create(user=u, reg_no='RD2', course=course, agreed_fee=1000)
        ids = self._course_ids('/api/v1/academics/courses/', branch_id=str(self.branch_a.pk))
        self.assertIn(str(course.pk), ids)

    def test_course_with_teacher_assignment_in_branch_matches(self):
        course = Course.objects.create(code='CT', title='Assigned Course', duration_months=6, total_fee=1000)
        TeacherAssignment.objects.create(teacher=self.tch_a, branch=self.branch_a, course=course)
        ids = self._course_ids('/api/v1/academics/courses/', branch_id=str(self.branch_a.pk))
        self.assertIn(str(course.pk), ids)

    def test_course_in_other_branch_excluded(self):
        ids = self._course_ids('/api/v1/academics/courses/', branch_id=str(self.branch_a.pk))
        self.assertNotIn(str(self.course_b.pk), ids)

    def test_catalogue_summary_counts_only_branch_rows(self):
        # second batch for course A in branch B
        Batch.objects.create(
            course=self.course_a, branch=self.branch_b, code='BA2', name='Batch A2',
            start_date=date(2026, 1, 1), end_date=date(2026, 6, 1),
        )
        CourseEnrolment.objects.create(student=self.stu_b, course=self.course_a, batch=self.batch_b, status='ACTIVE')
        res = self.client.get('/api/v1/academics/courses/summary/', {'branch_id': str(self.branch_a.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        rows = res.data.get('data', res.data) if isinstance(res.data, dict) else res.data
        row = next(r for r in rows if str(r['id']) == str(self.course_a.pk))
        self.assertEqual(row['batch_count'], 1)  # only batch in branch A


class StaffBranchScopingTests(BranchScopingSetup):
    def test_staff_only_excludes_students(self):
        ids = self._course_ids('/api/v1/accounts/users/', staff_only='true')
        self.assertNotIn(str(self.stu_a.pk), ids)
        self.assertNotIn(str(self.stu_b.pk), ids)
        self.assertIn(str(self.tch_a.pk), ids)

    def test_roles_multi_role_filter(self):
        ids = self._course_ids('/api/v1/accounts/users/', roles='TEACHER,ADMISSION_COUNSELOR,ACCOUNTANT,RECEPTIONIST')
        self.assertIn(str(self.tch_a.pk), ids)
        self.assertNotIn(str(self.stu_a.pk), ids)

    def test_teacher_assigned_via_teacher_assignment_surfaced(self):
        # teacher has no branch of their own but is assigned to branch A
        t = User.objects.create_user(username='t_nob', password='pw', role=self.teacher_role, branch=None)
        TeacherAssignment.objects.create(teacher=t, branch=self.branch_a, course=self.course_a)
        ids = self._course_ids('/api/v1/accounts/users/', branch_id=str(self.branch_a.pk), role='TEACHER')
        self.assertIn(str(t.pk), ids)

    def test_teacher_assigned_via_batch_surfaced(self):
        t = User.objects.create_user(username='t_batch', password='pw', role=self.teacher_role, branch=None)
        self.batch_a.teachers.add(t)
        ids = self._course_ids('/api/v1/accounts/users/', branch_id=str(self.branch_a.pk), role='TEACHER')
        self.assertIn(str(t.pk), ids)


class StudentBranchScopingTests(BranchScopingSetup):
    def test_branch_uuid_exposed(self):
        res = self.client.get('/api/v1/profiles/students/', {'branch_id': str(self.branch_a.pk), 'page': 1, 'page_size': 100})
        body = res.data.get('data', res.data) if isinstance(res.data, dict) else res.data
        rows = body.get('results', body) if isinstance(body, dict) else body
        row = next(r for r in rows if r['user_detail']['username'] == 'stu_a')
        self.assertEqual(str(row['branch']), str(self.branch_a.pk))

    def test_branch_uuid_falls_back_to_batch_branch(self):
        # student with no user.branch but batch in branch B
        u = User.objects.create_user(username='stu_batch', password='pw', role=self.student_role, branch=None)
        StudentProfile.objects.create(user=u, reg_no='RBATCH', batch=self.batch_b, agreed_fee=1000)
        res = self.client.get('/api/v1/profiles/students/', {'page': 1, 'page_size': 100})
        body = res.data.get('data', res.data) if isinstance(res.data, dict) else res.data
        rows = body.get('results', body) if isinstance(body, dict) else body
        row = next(r for r in rows if r['user_detail']['username'] == 'stu_batch')
        self.assertEqual(str(row['branch']), str(self.branch_b.pk))


class FinanceBranchScopingTests(BranchScopingSetup):
    def test_installments_branch_id_narrowing(self):
        i_a = Installment.objects.create(student=self.stu_a, installment_number=1, due_date=date(2999, 1, 1), amount=100)
        i_b = Installment.objects.create(student=self.stu_b, installment_number=1, due_date=date(2999, 1, 1), amount=100)
        res = self.client.get('/api/v1/finance/installments/', {'branch_id': str(self.branch_a.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        body = res.data.get('data', res.data) if isinstance(res.data, dict) else res.data
        rows = body.get('results', body) if isinstance(body, dict) else body
        ids = {str(r['id']) for r in rows}
        self.assertIn(str(i_a.pk), ids)
        self.assertNotIn(str(i_b.pk), ids)
