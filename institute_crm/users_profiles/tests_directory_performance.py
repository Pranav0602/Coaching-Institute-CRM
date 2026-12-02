"""Student directory performance: constant query bound + server pagination/filters."""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from finance.models import Installment, Payment, Refund, StudentFeePlan
from finance.services.finance_service import FinanceService
from users_profiles.models import StudentProfile


def _branch(code):
    return Branch.objects.create(code=code, name=code, city='X', address='A', phone='1', email=f'{code}@x.com')


class BulkFeeSummaryTests(TestCase):
    def setUp(self):
        self.branch = _branch('A')
        self.role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]

    def _student(self, username, reg, fee=Decimal('1000')):
        u = User.objects.create_user(username=username, password='pw', role=self.role, branch=self.branch)
        StudentProfile.objects.create(user=u, reg_no=reg, agreed_fee=fee)
        return u

    def test_bulk_matches_per_student_reconciliation(self):
        s1 = self._student('a', 'R1', Decimal('1000'))
        s2 = self._student('b', 'R2', Decimal('2000'))
        # s1: fee plan + payment; s2: unlinked payment + approved refund
        FinanceService.create_fee_plan(
            actor=None, student_user=s1, agreed_fee=Decimal('1000'), check_permissions=False,
            installment_duration='MONTHLY', num_installments=2, first_payment_date=date(2999, 1, 1),
        )
        Payment.objects.create(student=s1, amount=Decimal('250'), payment_mode='CASH', reference_number='p1')
        Payment.objects.create(student=s2, amount=Decimal('500'), payment_mode='CASH', reference_number='p2')
        Refund.objects.create(student=s2, amount=Decimal('100'), reason='x', status='APPROVED')

        bulk = FinanceService.bulk_student_fee_summaries([s1.pk, s2.pk])
        single1 = FinanceService.student_fee_summary(s1)
        single2 = FinanceService.student_fee_summary(s2)
        self.assertEqual(Decimal(bulk[str(s1.pk)]['total_paid']), Decimal(single1['total_paid']))
        self.assertEqual(Decimal(bulk[str(s1.pk)]['pending_balance']), Decimal(single1['pending_balance']))
        self.assertEqual(Decimal(bulk[str(s2.pk)]['total_paid']), Decimal(single2['total_paid']))
        self.assertEqual(Decimal(bulk[str(s2.pk)]['pending_balance']), Decimal(single2['pending_balance']))
        self.assertEqual(bulk[str(s1.pk)]['fee_status'], single1['fee_status'])
        self.assertEqual(bulk[str(s1.pk)]['next_due_date'], single1['next_due_date'])

    def test_bulk_constant_query_count(self):
        ids = [self._student(f'u{i}', f'R{i}').pk for i in range(15)]
        # warm
        FinanceService.bulk_student_fee_summaries(ids)
        with self.assertNumQueries(5):
            FinanceService.bulk_student_fee_summaries(ids)


class StudentDirectoryQueryBoundTests(APITestCase):
    """assertNumQueries bound for /profiles/students/ regardless of student count."""

    @classmethod
    def setUpTestData(cls):
        cls.branch = _branch('A')
        cls.super_role = Role.objects.get_or_create(code=Role.SUPER_ADMIN, defaults={'name': 'Super Admin'})[0]
        cls.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        cls.admin = User.objects.create_user(username='super', password='pw', role=cls.super_role)
        for i in range(12):
            u = User.objects.create_user(username=f's{i}', password='pw', role=cls.student_role, branch=cls.branch)
            profile = StudentProfile.objects.create(user=u, reg_no=f'R{i}', agreed_fee=Decimal('1000'))
            Installment.objects.create(student=u, installment_number=1, due_date=date(2999, 1, 1), amount=Decimal('1000'))
            Payment.objects.create(student=u, amount=Decimal('100'), payment_mode='CASH', reference_number=f'ref{i}')

    def test_directory_constant_queries_paginated(self):
        self.client.force_authenticate(self.admin)
        # +3 constant queries for placement_summary (placement prefetch x2 + offers scan).
        with self.assertNumQueries(11):
            res = self.client.get('/api/v1/profiles/students/', {'page': 1, 'page_size': 5, 'branch_id': str(self.branch.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        body = res.data.get('data', res.data)
        results = body.get('results', body) if isinstance(body, dict) else body
        self.assertEqual(len(results), 5)
        self.assertEqual(body.get('count'), 12)

    def test_directory_constant_queries_unpaginated(self):
        self.client.force_authenticate(self.admin)
        # +3 constant queries for placement_summary (placement prefetch x2 + offers scan).
        with self.assertNumQueries(10):
            res = self.client.get('/api/v1/profiles/students/', {'branch_id': str(self.branch.pk)})
        self.assertEqual(res.status_code, 200, res.data)

    def test_fee_summary_fields_present_and_correct(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get('/api/v1/profiles/students/', {'page': 1, 'page_size': 100, 'branch_id': str(self.branch.pk)})
        body = res.data.get('data', res.data)
        results = body.get('results', body) if isinstance(body, dict) else body
        row = results[0]
        self.assertEqual(Decimal(row['total_paid']), Decimal('100'))
        self.assertEqual(Decimal(row['pending_balance']), Decimal('900'))
        self.assertEqual(row['fee_status'], 'PARTIALLY_PAID')
        self.assertIn('branch', row)
        self.assertEqual(str(row['branch']), str(self.branch.pk))

    def test_server_side_filters(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get('/api/v1/profiles/students/', {'page': 1, 'page_size': 100, 'search': 's3', 'branch_id': str(self.branch.pk)})
        body = res.data.get('data', res.data)
        results = body.get('results', body) if isinstance(body, dict) else body
        names = {r['user_detail']['username'] for r in results}
        self.assertEqual(names, {'s3'})

    def test_metrics_endpoint(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get('/api/v1/profiles/students/metrics/', {'branch_id': str(self.branch.pk)})
        self.assertEqual(res.status_code, 200, res.data)
        data = res.data.get('data', res.data)
        self.assertEqual(data['total_count'], 12)
