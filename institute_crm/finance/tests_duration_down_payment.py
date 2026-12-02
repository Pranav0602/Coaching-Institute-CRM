"""Duration-based installments + down payment: scheduling, reconciliation, audit."""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from finance.models import Installment, Payment, Receipt, StudentFeePlan
from finance.services.finance_service import (
    FinanceService, add_interval, add_months_clamped, num_installments_for_duration,
)
from users_profiles.models import StudentProfile


def _branch(code='A'):
    return Branch.objects.create(code=code, name=code, city='X', address='A', phone='1', email=f'{code}@x.com')


class CalendarSafeSchedulingTests(TestCase):
    def test_month_end_clamping(self):
        self.assertEqual(add_months_clamped(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months_clamped(date(2026, 1, 31), 2), date(2026, 3, 31))
        self.assertEqual(add_months_clamped(date(2026, 3, 31), 1), date(2026, 4, 30))
        self.assertEqual(add_months_clamped(date(2024, 2, 29), 12), date(2025, 2, 28))
        self.assertEqual(add_months_clamped(date(2024, 2, 29), 48), date(2028, 2, 29))

    def test_anchor_plus_k_interval_not_iterative(self):
        # Jan 31 + k*1mo clamps against the ANCHOR, not the previous result.
        self.assertEqual(add_interval(date(2026, 1, 31), 'MONTHLY', 1), date(2026, 2, 28))
        self.assertEqual(add_interval(date(2026, 1, 31), 'MONTHLY', 2), date(2026, 3, 31))
        self.assertEqual(add_interval(date(2026, 1, 31), 'MONTHLY', 3), date(2026, 4, 30))

    def test_one_and_half_months_is_45_days(self):
        anchor = date(2026, 1, 31)
        self.assertEqual(add_interval(anchor, 'ONE_AND_HALF_MONTHS', 1), anchor + timedelta(days=45))
        self.assertEqual(add_interval(anchor, 'ONE_AND_HALF_MONTHS', 2), anchor + timedelta(days=90))

    def test_two_and_three_months(self):
        anchor = date(2026, 1, 15)
        self.assertEqual(add_interval(anchor, 'TWO_MONTHS', 2), date(2026, 5, 15))
        self.assertEqual(add_interval(anchor, 'THREE_MONTHS', 1), date(2026, 4, 15))

    def test_num_installments_from_duration_months(self):
        self.assertEqual(num_installments_for_duration(6, 'MONTHLY'), 6)
        self.assertEqual(num_installments_for_duration(6, 'ONE_AND_HALF_MONTHS'), 4)
        self.assertEqual(num_installments_for_duration(6, 'TWO_MONTHS'), 3)
        self.assertEqual(num_installments_for_duration(6, 'THREE_MONTHS'), 2)
        self.assertEqual(num_installments_for_duration(7, 'TWO_MONTHS'), 4)  # ceil
        self.assertEqual(num_installments_for_duration(None, 'MONTHLY', fallback=3), 3)

    def test_generated_schedule_reconciles_remaining_after_down_payment(self):
        rows = FinanceService.generate_installment_schedule(
            agreed_fee=Decimal('10000'), down_payment=Decimal('1000'),
            installment_duration='MONTHLY', first_payment_date=date(2026, 1, 10), num_installments=4,
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(r['amount'] for r in rows), Decimal('9000.00'))
        # anchor + k*interval, k=1,2,...
        self.assertEqual([r['due_date'] for r in rows], [
            '2026-02-10', '2026-03-10', '2026-04-10', '2026-05-10',
        ])

    def test_full_upfront_yields_empty_schedule(self):
        rows = FinanceService.generate_installment_schedule(
            agreed_fee=Decimal('5000'), down_payment=Decimal('5000'),
            installment_duration='MONTHLY', first_payment_date=date(2026, 1, 10),
        )
        self.assertEqual(rows, [])


class DownPaymentReconciliationTests(TestCase):
    def setUp(self):
        self.branch = _branch()
        role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.student = User.objects.create_user(username='s', password='pw', role=role, branch=self.branch)
        StudentProfile.objects.create(user=self.student, reg_no='R1', agreed_fee=Decimal('10000'))
        self.actor_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'R'})[0]
        self.actor = User.objects.create_user(username='rec', password='pw', role=self.actor_role, branch=self.branch)

    def test_down_payment_recorded_atomically_and_deducted(self):
        plan = FinanceService.create_fee_plan(
            actor=self.actor, student_user=self.student, agreed_fee=Decimal('10000'),
            installment_duration='MONTHLY', down_payment=Decimal('2000'),
            down_payment_mode='UPI', down_payment_reference='REF-123',
            first_payment_date=date(2999, 1, 10), num_installments=4,
        )
        self.assertEqual(plan.total_amount, Decimal('10000.00'))
        self.assertEqual(plan.down_payment, Decimal('2000.00'))
        self.assertEqual(plan.installment_duration, 'MONTHLY')
        # scheduled installments total remaining_fee = agreed - down_payment
        scheduled = sum((i.amount for i in plan.installments.all()), Decimal('0'))
        self.assertEqual(scheduled, Decimal('8000.00'))
        self.assertEqual(scheduled + plan.down_payment, plan.total_amount)
        # down payment recorded as Payment + Receipt
        pay = Payment.objects.get(student=self.student)
        self.assertEqual(pay.amount, Decimal('2000.00'))
        self.assertEqual(pay.payment_mode, 'UPI')
        self.assertEqual(pay.reference_number, 'REF-123')
        self.assertTrue(Receipt.objects.filter(payment=pay).exists())
        # total_paid includes down payment; pending deducts it without double-count
        summary = FinanceService.student_fee_summary(self.student)
        self.assertEqual(Decimal(summary['total_paid']), Decimal('2000.00'))
        self.assertEqual(Decimal(summary['pending_balance']), Decimal('8000.00'))
        self.assertEqual(Decimal(summary['billed_total']), Decimal('10000.00'))
        self.assertEqual(summary['fee_status'], 'PARTIALLY_PAID')
        # next_due_date points to first unpaid installment after down payment
        self.assertEqual(summary['next_due_date'], '2999-02-10')

    def test_full_upfront_down_payment_is_paid(self):
        plan = FinanceService.create_fee_plan(
            actor=self.actor, student_user=self.student, agreed_fee=Decimal('5000'),
            installment_duration='MONTHLY', down_payment=Decimal('5000'),
            first_payment_date=date(2026, 1, 10),
        )
        self.assertEqual(plan.down_payment, Decimal('5000.00'))
        self.assertEqual(plan.installments.count(), 0)
        summary = FinanceService.student_fee_summary(self.student)
        self.assertEqual(Decimal(summary['pending_balance']), Decimal('0.00'))
        self.assertEqual(Decimal(summary['total_paid']), Decimal('5000.00'))
        self.assertEqual(summary['fee_status'], 'PAID')
        self.assertIsNone(summary['next_due_date'])
        self.assertIsNone(summary['next_due'])
        self.assertEqual(Payment.objects.filter(student=self.student).count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)

    def test_down_payment_cannot_exceed_agreed_fee(self):
        with self.assertRaises(Exception):
            FinanceService.create_fee_plan(
                actor=self.actor, student_user=self.student, agreed_fee=Decimal('1000'),
                down_payment=Decimal('1001'), installment_duration='MONTHLY',
            )

    def test_explicit_installments_backwards_compatible(self):
        rows = [
            {'due_date': '2026-02-10', 'amount': '2500.00'},
            {'due_date': '2026-03-10', 'amount': '2500.00'},
        ]
        plan = FinanceService.create_fee_plan(
            actor=self.actor, student_user=self.student, agreed_fee=Decimal('5000'), installments=rows,
        )
        self.assertEqual(plan.num_installments, 2)
        self.assertEqual(plan.down_payment, Decimal('0.00'))
        self.assertEqual(Payment.objects.filter(student=self.student).count(), 0)

    def test_explicit_installments_plus_down_payment_reconcile(self):
        # explicit rows total remaining (agreed - down_payment)
        rows = [
            {'due_date': '2999-02-10', 'amount': '1500.00'},
            {'due_date': '2999-03-10', 'amount': '1500.00'},
        ]
        plan = FinanceService.create_fee_plan(
            actor=self.actor, student_user=self.student, agreed_fee=Decimal('5000'),
            installments=rows, down_payment=Decimal('2000'), down_payment_mode='CASH',
        )
        self.assertEqual(plan.down_payment, Decimal('2000.00'))
        scheduled = sum((i.amount for i in plan.installments.all()), Decimal('0'))
        self.assertEqual(scheduled + plan.down_payment, plan.total_amount)
        summary = FinanceService.student_fee_summary(self.student)
        self.assertEqual(Decimal(summary['pending_balance']), Decimal('3000.00'))


class AdmissionDurationAPITests(APITestCase):
    def setUp(self):
        self.branch = _branch()
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.client.force_authenticate(self.reception)

    def test_create_student_duration_down_payment(self):
        payload = {
            'first_name': 'Asha', 'email': 'asha@x.com', 'branch': str(self.branch.pk),
            'agreed_fee': '12000.00',
            'installment_duration': 'THREE_MONTHS',
            'first_payment_date': '2026-01-10',
            'down_payment': '3000.00',
            'down_payment_mode': 'CARD',
            'down_payment_reference': 'CARD-9',
        }
        res = self.client.post('/api/v1/accounts/users/create-student/', payload, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        user_id = res.data['user']['id']
        plan = StudentFeePlan.objects.get(student_id=user_id)
        self.assertEqual(plan.installment_duration, 'THREE_MONTHS')
        self.assertEqual(plan.down_payment, Decimal('3000.00'))
        scheduled = sum((i.amount for i in plan.installments.all()), Decimal('0'))
        self.assertEqual(scheduled, Decimal('9000.00'))
        # 12000 agreed, 4 months default tenure / 3-month interval -> ceil(4/3)=2 installments... verify totals
        self.assertEqual(scheduled + plan.down_payment, plan.total_amount)
        pay = Payment.objects.get(student_id=user_id)
        self.assertEqual(pay.amount, Decimal('3000.00'))
        self.assertEqual(pay.payment_mode, 'CARD')
        self.assertTrue(Receipt.objects.filter(payment=pay).exists())

    def test_create_student_rejects_down_payment_above_fee(self):
        payload = {
            'first_name': 'Asha', 'email': 'asha@x.com', 'branch': str(self.branch.pk),
            'agreed_fee': '1000.00', 'down_payment': '5000.00', 'installment_duration': 'MONTHLY',
        }
        res = self.client.post('/api/v1/accounts/users/create-student/', payload, format='json')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(StudentProfile.objects.count(), 0)  # atomic rollback
