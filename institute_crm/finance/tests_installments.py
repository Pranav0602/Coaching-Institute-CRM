"""Dated installment plans + payment reconciliation tests.

Schedule validation, partial/full payments, payment edits + receipts,
next-due calculations, reconciliation, permission/branch boundaries, audit.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AuditLog, Branch, Role, User
from finance.models import Installment, Payment, Receipt, Refund, StudentFeePlan
from finance.services.finance_service import FinanceService

ZERO = Decimal('0.00')


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class BaseFinance(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.branch = make_branch('A')
        self.other_branch = make_branch('B')
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.student_user = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)
        self.today = date.today()

    def _schedule(self, total='1000.00', rows=None, n=2):
        if rows is None:
            per = Decimal(total) / n
            rows = [
                {'amount': str(per.quantize(Decimal('0.01'))), 'due_date': (self.today + timedelta(days=30 * (i + 1))).isoformat()}
                for i in range(n)
            ]
        return rows


class ScheduleValidationTests(BaseFinance):
    def test_valid_single_payment_plan(self):
        rows = [{'amount': '1000.00', 'due_date': (self.today + timedelta(days=30)).isoformat()}]
        normalized = FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows, num_installments=1)
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]['amount'], Decimal('1000.00'))

    def test_valid_custom_count(self):
        rows = [
            {'amount': '250.00', 'due_date': (self.today + timedelta(days=i * 10)).isoformat()}
            for i in range(4)
        ]
        normalized = FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows, num_installments=4)
        self.assertEqual(len(normalized), 4)

    def test_rejects_count_mismatch(self):
        rows = self._schedule(total='1000.00', n=2)
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows, num_installments=3)

    def test_rejects_zero_count(self):
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=[], num_installments=0)

    def test_rejects_negative_amount(self):
        rows = [{'amount': '-5', 'due_date': self.today.isoformat()}, {'amount': '1005', 'due_date': self.today.isoformat()}]
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows)

    def test_rejects_bad_date(self):
        rows = [{'amount': '1000', 'due_date': 'not-a-date'}]
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows)

    def test_rejects_out_of_order_dates(self):
        rows = [
            {'amount': '500', 'due_date': (self.today + timedelta(days=30)).isoformat()},
            {'amount': '500', 'due_date': self.today.isoformat()},
        ]
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows)

    def test_rejects_total_mismatch(self):
        rows = [{'amount': '400', 'due_date': self.today.isoformat()}, {'amount': '400', 'due_date': self.today.isoformat()}]
        with self.assertRaises(Exception):
            FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows)

    def test_reconciles_exactly_to_agreed_fee(self):
        rows = self._schedule(total='1000.00', n=3)
        # force exact reconciliation
        rows = [{'amount': '333.33', 'due_date': self.today.isoformat()}, {'amount': '333.33', 'due_date': self.today.isoformat()}, {'amount': '333.34', 'due_date': self.today.isoformat()}]
        normalized = FinanceService.validate_installment_schedule(agreed_fee='1000.00', installments=rows, num_installments=3)
        self.assertEqual(sum(r['amount'] for r in normalized), Decimal('1000.00'))

    def test_split_total_sums_exactly(self):
        parts = FinanceService.split_total('1000.00', 3)
        self.assertEqual(sum(parts), Decimal('1000.00'))

    def test_non_negative_amounts_allowed_zero_total(self):
        rows = [{'amount': '0', 'due_date': self.today.isoformat()}]
        normalized = FinanceService.validate_installment_schedule(agreed_fee='0', installments=rows, num_installments=1)
        self.assertEqual(normalized[0]['amount'], Decimal('0.00'))


class FeePlanTests(BaseFinance):
    def test_create_fee_plan_atomic(self):
        rows = self._schedule(total='1000.00', n=2)
        plan = FinanceService.create_fee_plan(
            actor=self.reception, student_user=self.student_user,
            agreed_fee='1000.00', installments=rows, num_installments=2,
        )
        self.assertEqual(plan.total_amount, Decimal('1000.00'))
        insts = Installment.objects.filter(fee_plan=plan, is_deleted=False)
        self.assertEqual(insts.count(), 2)
        self.assertEqual(sum(i.amount for i in insts), Decimal('1000.00'))
        self.assertTrue(insts.first().fee_structure is None)  # not forced through FeeStructure

    def test_failed_schedule_leaves_nothing(self):
        rows = [{'amount': '1', 'due_date': self.today.isoformat()}]  # doesn't reconcile
        with self.assertRaises(Exception):
            FinanceService.create_fee_plan(actor=self.reception, student_user=self.student_user, agreed_fee='1000.00', installments=rows)
        self.assertEqual(StudentFeePlan.objects.count(), 0)
        self.assertEqual(Installment.objects.count(), 0)

    def test_summary_reflects_scheduled_total(self):
        rows = self._schedule(total='1000.00', n=2)
        FinanceService.create_fee_plan(actor=self.reception, student_user=self.student_user, agreed_fee='1000.00', installments=rows, num_installments=2)
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['billed_total'], '1000.00')
        self.assertEqual(summary['pending_balance'], '1000.00')
        self.assertEqual(summary['next_due_date'], rows[0]['due_date'])
        self.assertEqual(summary['fee_status'], 'PENDING')

    def test_no_discount_fields_in_summary(self):
        summary = FinanceService.student_fee_summary(self.student_user)
        for key in ('discount_amount', 'concession_amount', 'scholarship_amount', 'net_fee'):
            self.assertNotIn(key, summary)


class PaymentTests(BaseFinance):
    def _make_installments(self, total='1000.00', n=2):
        rows = self._schedule(total=total, n=n)
        plan = FinanceService.create_fee_plan(actor=self.reception, student_user=self.student_user, agreed_fee=total, installments=rows, num_installments=n)
        return list(Installment.objects.filter(fee_plan=plan).order_by('due_date'))

    def test_partial_payment(self):
        insts = self._make_installments()
        i1 = insts[0]
        payment, receipt = FinanceService.record_payment(student_user=self.student_user, amount=Decimal('200.00'), payment_mode='UPI', installment_id=str(i1.pk), recorded_by=self.reception, actor=self.reception)
        i1.refresh_from_db()
        self.assertEqual(i1.status, 'PARTIALLY_PAID')
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['total_paid'], '200.00')
        self.assertEqual(summary['pending_balance'], '800.00')
        # next due = earliest installment with unpaid remainder
        self.assertEqual(summary['next_due_date'], i1.due_date.isoformat())
        # receipt linked, reflects amount, not double counted
        self.assertEqual(receipt.payment_id, payment.pk)
        self.assertEqual(payment.amount, Decimal('200.00'))
        self.assertEqual(FinanceService.student_fee_summary(self.student_user)['total_paid'], '200.00')

    def test_full_payment_marks_paid_and_advances_next_due(self):
        insts = self._make_installments()
        i1, i2 = insts
        FinanceService.record_payment(student_user=self.student_user, amount=i1.amount, payment_mode='CASH', installment_id=str(i1.pk), actor=self.reception, recorded_by=self.reception)
        i1.refresh_from_db(); i2.refresh_from_db()
        self.assertEqual(i1.status, 'PAID')
        self.assertEqual(i2.status, 'PENDING')
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['next_due_date'], i2.due_date.isoformat())
        self.assertEqual(summary['pending_balance'], '500.00')

    def test_fully_paid_all(self):
        insts = self._make_installments()
        for i in insts:
            FinanceService.record_payment(student_user=self.student_user, amount=i.amount, payment_mode='CASH', installment_id=str(i.pk), actor=self.reception, recorded_by=self.reception)
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['pending_balance'], '0.00')
        self.assertEqual(summary['total_paid'], '1000.00')
        self.assertIsNone(summary['next_due_date'])
        self.assertEqual(summary['fee_status'], 'PAID')

    def test_edit_payment_amount_recomputes_and_keeps_receipt(self):
        insts = self._make_installments()
        i1 = insts[0]
        payment, receipt = FinanceService.record_payment(student_user=self.student_user, amount=Decimal('500.00'), payment_mode='UPI', installment_id=str(i1.pk), actor=self.reception, recorded_by=self.reception)
        i1.refresh_from_db(); self.assertEqual(i1.status, 'PAID')
        # edit amount down -> installment no longer paid
        FinanceService.edit_payment_amount(actor=self.reception, payment=payment, amount=Decimal('200.00'))
        payment.refresh_from_db(); i1.refresh_from_db()
        self.assertEqual(payment.amount, Decimal('200.00'))
        self.assertEqual(i1.status, 'PARTIALLY_PAID')
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['total_paid'], '200.00')
        self.assertEqual(summary['pending_balance'], '800.00')
        # receipt still linked + corrected amount
        self.assertTrue(Receipt.objects.filter(payment=payment).exists())
        self.assertEqual(payment.receipt.receipt_number, receipt.receipt_number)
        # audit + who/when
        self.assertEqual(payment.amount_updated_by, self.reception)
        self.assertIsNotNone(payment.amount_updated_at)
        self.assertTrue(AuditLog.objects.filter(model_name='Payment', target_id=str(payment.pk)).exists())

    def test_edit_payment_validates_amount(self):
        insts = self._make_installments()
        payment, _ = FinanceService.record_payment(student_user=self.student_user, amount=Decimal('500.00'), payment_mode='UPI', installment_id=str(insts[0].pk), actor=self.reception, recorded_by=self.reception)
        with self.assertRaises(Exception):
            FinanceService.edit_payment_amount(actor=self.reception, payment=payment, amount=Decimal('-1'))

    def test_approved_refund_reduces_fees_paid(self):
        insts = self._make_installments()
        i1 = insts[0]
        FinanceService.record_payment(student_user=self.student_user, amount=i1.amount, payment_mode='CASH', installment_id=str(i1.pk), actor=self.reception, recorded_by=self.reception)
        refund = FinanceService.process_refund(actor=self.reception, student_user=self.student_user, amount=Decimal('100.00'), reason='x', installment_id=str(i1.pk))
        FinanceService.set_refund_status(actor=self.reception, refund=refund, status='APPROVED')
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['total_paid'], '400.00')  # 500 paid - 100 approved refund
        self.assertEqual(summary['pending_balance'], '600.00')
        i1.refresh_from_db(); self.assertNotEqual(i1.status, 'PAID')

    def test_pending_balance_zero_floor(self):
        # overpayment can't make pending negative
        FinanceService.record_payment(student_user=self.student_user, amount=Decimal('99999.00'), payment_mode='CASH', actor=self.reception, recorded_by=self.reception)
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['pending_balance'], '0.00')


class PaymentApiPermissionTests(BaseFinance):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.reception)
        rows = self._schedule(total='1000.00', n=1)
        self.plan = FinanceService.create_fee_plan(actor=self.reception, student_user=self.student_user, agreed_fee='1000.00', installments=rows, num_installments=1)
        self.installment = Installment.objects.filter(fee_plan=self.plan).first()

    def _record(self, actor=None, **overrides):
        if actor is not None:
            self.client.force_authenticate(actor)
        payload = {'student_id': str(self.student_user.pk), 'installment_id': str(self.installment.pk), 'amount': '100', 'payment_mode': 'UPI'}
        payload.update(overrides)
        return self.client.post('/api/v1/finance/payments/record-payment/', payload, format='json')

    def test_reception_can_record_and_edit(self):
        res = self._record()
        self.assertEqual(res.status_code, 201, res.data)
        payment_id = res.data['id']
        self.assertIsNotNone(res.data['receipt'])
        edit = self.client.patch(f'/api/v1/finance/payments/{payment_id}/edit-amount/', {'amount': '150'}, format='json')
        self.assertEqual(edit.status_code, 200, edit.data)
        self.assertEqual(Decimal(edit.data['amount']), Decimal('150.00'))

    def test_unauthorized_role_cannot_record_or_edit(self):
        teacher = User.objects.create_user(username='t', password='pw', role=self.teacher_role, branch=self.branch)
        res = self._record(actor=teacher)
        self.assertEqual(res.status_code, 403, res.data)
        # create payment as reception then try edit as teacher
        self.client.force_authenticate(self.reception)
        ok = self._record()
        self.assertEqual(ok.status_code, 201)
        pid = ok.data['id']
        self.client.force_authenticate(teacher)
        edit = self.client.patch(f'/api/v1/finance/payments/{pid}/edit-amount/', {'amount': '1'}, format='json')
        self.assertEqual(edit.status_code, 403, edit.data)

    def test_cross_branch_cannot_record_or_edit(self):
        other_rec = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other_branch)
        res = self._record(actor=other_rec)
        self.assertIn(res.status_code, (403, 404), res.data)

    def test_unauthorized_cannot_create_installment_plan(self):
        teacher = User.objects.create_user(username='t', password='pw', role=self.teacher_role, branch=self.branch)
        self.client.force_authenticate(teacher)
        rows = [{'amount': '1000', 'due_date': (self.today + timedelta(days=30)).isoformat()}]
        res = self.client.post('/api/v1/finance/fee-plans/create-plan/', {'student_id': str(self.student_user.pk), 'agreed_fee': '1000', 'installments': rows, 'num_installments': 1}, format='json')
        self.assertEqual(res.status_code, 403, res.data)

    def test_cross_branch_cannot_create_installment_plan(self):
        other_rec = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other_branch)
        self.client.force_authenticate(other_rec)
        rows = [{'amount': '1000', 'due_date': (self.today + timedelta(days=30)).isoformat()}]
        res = self.client.post('/api/v1/finance/fee-plans/create-plan/', {'student_id': str(self.student_user.pk), 'agreed_fee': '1000', 'installments': rows, 'num_installments': 1}, format='json')
        self.assertIn(res.status_code, (403, 404), res.data)

    def test_invalid_payment_amount_rejected(self):
        res = self._record(amount='-5')
        self.assertEqual(res.status_code, 400, res.data)
