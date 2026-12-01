"""Directory API filters on /accounts/users/: role, active/inactive, branch scope; multi-branch narrowing-only.

Covers the SuperAdmin student + staff directory contracts (and that nothing widens a caller's
existing UserService.visible_users scope). Staff scope itself is a UI concern layered on `role`.
"""
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User

STAFF_ROLES = ('TEACHER', 'ADMISSION_COUNSELOR', 'ACCOUNTANT', 'RECEPTIONIST')


def branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class DirectoryFilterTests(APITestCase):
    def setUp(self):
        self.super_role = Role.objects.get_or_create(code=Role.SUPER_ADMIN, defaults={'name': 'Super Admin'})[0]
        self.admin_role = Role.objects.get_or_create(code=Role.BRANCH_ADMIN, defaults={'name': 'Branch Admin'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        self.counselor_role = Role.objects.get_or_create(code=Role.ADMISSION_COUNSELOR, defaults={'name': 'Admission Counselor'})[0]
        self.accountant_role = Role.objects.get_or_create(code=Role.ACCOUNTANT, defaults={'name': 'Accountant'})[0]
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.parent_role = Role.objects.get_or_create(code=Role.PARENT, defaults={'name': 'Parent'})[0]

        self.branch_a = branch('A')
        self.branch_b = branch('B')
        self.branch_c = branch('C')

        self.super_admin = User.objects.create_user(username='super', password='pw', role=self.super_role)

        # staff across branches
        self.teacher_a = self._mk('teacher_a', self.teacher_role, self.branch_a)
        self.teacher_b = self._mk('teacher_b', self.teacher_role, self.branch_b, is_active=False)
        self.counselor_a = self._mk('counselor_a', self.counselor_role, self.branch_a)
        self.accountant_c = self._mk('accountant_c', self.accountant_role, self.branch_c)
        self.reception_b = self._mk('reception_b', self.reception_role, self.branch_b)
        # non-staff roles
        self.student_a = self._mk('student_a', self.student_role, self.branch_a)
        self.parent_a = self._mk('parent_a', self.parent_role, self.branch_a)
        self.branch_admin_a = self._mk('branch_admin_a', self.admin_role, self.branch_a)
        self.other_admin = self._mk('other_admin', self.super_role, self.branch_b)

    def _mk(self, username, role, br, is_active=True):
        return User.objects.create_user(
            username=username, password='pw', role=role, branch=br,
            first_name=username, last_name='X', email=f'{username}@x.com', is_active=is_active,
        )

    def _names(self, **params):
        res = self.client.get(reverse('user-list'), params)
        self.assertEqual(res.status_code, 200, res.data)
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        if isinstance(body, dict) and 'results' in body:
            body = body['results']
        return {u['username'] for u in body}

    # ----------------------------------------------------------- role filter

    def test_role_filter_single_staff_role(self):
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self._names(role='TEACHER'), {'teacher_a', 'teacher_b'})
        self.assertEqual(self._names(role='RECEPTIONIST'), {'reception_b'})

    def test_role_filter_excludes_students_and_admins_when_staff_role_chosen(self):
        self.client.force_authenticate(self.super_admin)
        names = self._names(role='TEACHER')
        self.assertNotIn('student_a', names)
        self.assertNotIn('branch_admin_a', names)
        self.assertNotIn('other_admin', names)

    def test_staff_scope_can_be_composed_from_staff_roles(self):
        # The staff directory restricts to the established staff roles client + server side.
        self.client.force_authenticate(self.super_admin)
        staff = set()
        for code in STAFF_ROLES:
            staff |= self._names(role=code)
        self.assertEqual(staff, {'teacher_a', 'teacher_b', 'counselor_a', 'accountant_c', 'reception_b'})
        self.assertNotIn('student_a', staff)
        self.assertNotIn('parent_a', staff)

    # ------------------------------------------------------- active/inactive

    def test_is_active_true_filter(self):
        self.client.force_authenticate(self.super_admin)
        names = self._names(is_active='true')
        self.assertIn('teacher_a', names)
        self.assertNotIn('teacher_b', names)  # inactive

    def test_is_active_false_filter(self):
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self._names(role='TEACHER', is_active='false'), {'teacher_b'})

    def test_is_active_composes_with_role_and_branch(self):
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(
            self._names(role='TEACHER', is_active='true', branch_id=str(self.branch_a.pk)),
            {'teacher_a'},
        )

    # ---------------------------------------------------------- branch scope

    def test_branch_id_filter(self):
        self.client.force_authenticate(self.super_admin)
        names = self._names(branch_id=str(self.branch_a.pk))
        self.assertIn('teacher_a', names)
        self.assertNotIn('teacher_b', names)

    def test_multi_branch_repeated_param(self):
        self.client.force_authenticate(self.super_admin)
        res = self.client.get(reverse('user-list'), {'branch_ids': [str(self.branch_a.pk), str(self.branch_b.pk)]})
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        names = {u['username'] for u in body}
        self.assertIn('teacher_a', names)
        self.assertIn('teacher_b', names)
        self.assertNotIn('accountant_c', names)  # branch C excluded

    def test_multi_branch_axios_bracket_param(self):
        # axios serialises arrays as branch_ids[]=a&branch_ids[]=b
        self.client.force_authenticate(self.super_admin)
        url = reverse('user-list') + f"?branch_ids%5B%5D={self.branch_a.pk}&branch_ids%5B%5D={self.branch_c.pk}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200, res.data)
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        names = {u['username'] for u in body}
        self.assertIn('teacher_a', names)
        self.assertIn('accountant_c', names)
        self.assertNotIn('teacher_b', names)

    def test_multi_branch_comma_joined_param(self):
        self.client.force_authenticate(self.super_admin)
        res = self.client.get(reverse('user-list'), {'branch_ids': f'{self.branch_a.pk},{self.branch_c.pk}'})
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        names = {u['username'] for u in body}
        self.assertIn('teacher_a', names)
        self.assertIn('accountant_c', names)
        self.assertNotIn('teacher_b', names)

    def test_clearing_branch_filter_returns_all_branches(self):
        self.client.force_authenticate(self.super_admin)
        narrowed = self._names(role='TEACHER', branch_id=str(self.branch_a.pk))
        self.assertEqual(narrowed, {'teacher_a'})
        # clear -> no branch param
        self.assertEqual(self._names(role='TEACHER'), {'teacher_a', 'teacher_b'})

    def test_search_composes_with_branch_and_role(self):
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(
            self._names(search='teacher', role='TEACHER', branch_id=str(self.branch_b.pk)),
            {'teacher_b'},
        )

    # -------------------------------------------- branch isolation / no widen

    def test_branch_admin_cannot_widen_with_branch_ids(self):
        admin_a = self.branch_admin_a
        self.client.force_authenticate(admin_a)
        res = self.client.get(reverse('user-list'), {'branch_ids': [str(self.branch_b.pk), str(self.branch_c.pk)]})
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        names = {u['username'] for u in body}
        self.assertNotIn('teacher_b', names)
        self.assertNotIn('accountant_c', names)
        self.assertNotIn('reception_b', names)
        # everything returned is in the admin's own branch (or an unassigned teacher)
        self.assertTrue(all(u['branch'] in (str(self.branch_a.pk), None) for u in body))

    def test_branch_admin_multi_branch_only_narrows_own_branch(self):
        self.client.force_authenticate(self.branch_admin_a)
        res = self.client.get(reverse('user-list'), {'branch_ids': [str(self.branch_a.pk), str(self.branch_b.pk)]})
        body = res.data['data'] if isinstance(res.data, dict) and 'data' in res.data else res.data
        names = {u['username'] for u in body}
        self.assertIn('teacher_a', names)
        self.assertNotIn('teacher_b', names)

    def test_branch_admin_cannot_filter_to_other_branch(self):
        self.client.force_authenticate(self.branch_admin_a)
        self.assertEqual(self._names(role='TEACHER', branch_id=str(self.branch_b.pk)), set())

    def test_soft_deleted_users_excluded(self):
        ghost = self._mk('ghost', self.teacher_role, self.branch_a)
        ghost.is_deleted = True
        ghost.is_active = False
        ghost.save()
        self.client.force_authenticate(self.super_admin)
        self.assertNotIn('ghost', self._names(role='TEACHER'))
