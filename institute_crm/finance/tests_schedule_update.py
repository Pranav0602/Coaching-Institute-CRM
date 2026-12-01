"""Installment schedule reads + atomic whole-schedule updates.

Every internal-staff role with student visibility can view + edit; students and
parents are read-only; branch isolation; valid/invalid edits; partially-paid
history; derived summaries; audit; no created_by dependence; legacy + no-plan.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AuditLog, Branch, Role, User
from academics.models import Course
from finance.models import FeeStructure, Installment, Payment, Receipt, Refund, StudentFeePlan
from finance.services.finance_service import FinanceService
from users_profiles.models import StudentProfile

ZERO = Decimal('0.00')


def make_branch(code):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class ScheduleBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.branch = make_branch('A')
        self.other = make_branch('B')
        self.course = Course.objects.create(code='C', title='Course', total_fee=1000)
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.student_user = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)
        self.profile = StudentProfile.objects.create(user=self.student_user, reg_no='R1', agreed_fee=Decimal('1000.00'), course=self.course)
        self.today = date.today()
        # receptionist in branch A
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.client.force_authenticate(self.reception)

    def _student_id(self):
        return str(self.student_user.pk)

    def _make_plan(self, created_by=None, n=2, total='1000.00'):
        per = (Decimal(total) / n).quantize(Decimal('0.01'))
        rows = [
            {'amount': str(per), 'due_date': (self.today + timedelta(days=30 * (i + 1))).isoformat()}
            for i in range(n)
        ]
        # fix rounding on last row
        total_d = Decimal(total)
        rows[-1]['amount'] = str((total_d - per * (n - 1)).quantize(Decimal('0.01')))
        return FinanceService.create_fee_plan(
            actor=created_by or self.reception, student_user=self.student_user,
            agreed_fee=total, installments=rows, num_installments=n,
        )

    def _rows(self, total='1000.00', n=2, start_offset=30):
        per = (Decimal(total) / n).quantize(Decimal('0.01'))
        rows = [
            {'amount': str(per), 'due_date': (self.today + timedelta(days=start_offset * (i + 1))).isoformat()}
            for i in range(n)
        ]
        rows[-1]['amount'] = str((Decimal(total) - per * (n - 1)).quantize(Decimal('0.01')))
        return rows

    def _update_payload(self, installments, num=None, student_id=None):
        return {
            'student_id': student_id or self._student_id(),
            'num_installments': num if num is not None else len(installments),
            'installments': installments,
        }

    def _update(self, payload, actor=None):
        if actor is not None:
            self.client.force_authenticate(actor)
        return self.client.post('/api/v1/finance/fee-plans/update-plan/', payload, format='json')


class ScheduleReadTests(ScheduleBase):
    def test_installments_listing_shows_full_schedule(self):
        self._make_plan(n=3)
        res = self.client.get('/api/v1/finance/installments/', {'student_id': self._student_id()})
        self.assertEqual(res.status_code, 200)
        items = res.data['results'] if isinstance(res.data, dict) and 'results' in res.data else res.data
        self.assertEqual(len(items), 3)
        keys = items[0].keys()
        for k in ('installment_number', 'due_date', 'amount', 'paid_amount', 'remaining_amount', 'status'):
            self.assertIn(k, keys)

    def test_schedule_not_dependent_on_created_by(self):
        other = User.objects.create_user(username='rec2', password='pw', role=self.reception_role, branch=self.branch)
        self._make_plan(created_by=other, n=2)
        res = self.client.get('/api/v1/finance/installments/', {'student_id': self._student_id()})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(len(res.data['results'] if isinstance(res.data, dict) and 'results' in res.data else res.data) == 2)

    def test_cross_branch_read_blocked(self):
        self._make_plan(n=1, total='1000.00')
        other_rec = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other)
        self.client.force_authenticate(other_rec)
        res = self.client.get('/api/v1/finance/installments/', {'student_id': self._student_id()})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['results'] if isinstance(res.data, dict) and 'results' in res.data else res.data), 0)

    def test_student_read_only(self):
        self._make_plan(n=1, total='1000.00')
        self.client.force_authenticate(self.student_user)
        # can read own
        res = self.client.get('/api/v1/finance/installments/', {'student_id': self._student_id()})
        self.assertEqual(res.status_code, 200)
        # cannot edit
        edit = self.client.post('/api/v1/finance/fee-plans/update-plan/', self._update_payload(self._rows(n=1, total='1000.00')), format='json')
        self.assertEqual(edit.status_code, 403, edit.data)


class SchedulePermissionTests(ScheduleBase):
    def test_all_internal_staff_roles_can_edit(self):
        roles = [Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.RECEPTIONIST, Role.ADMISSION_COUNSELOR, Role.TEACHER, Role.ACCOUNTANT]
        for i, code in enumerate(roles):
            role = Role.objects.get_or_create(code=code, defaults={'name': code})[0]
            actor = User.objects.create_user(username=f'u{i}', password='pw', role=role, branch=self.branch)
            self._make_plan(n=1, total='1000.00')
            res = self._update(self._update_payload(self._rows(n=2, total='1000.00')), actor=actor)
            # teacher scope: only assigned students; others (staff roles) should pass.
            if code == Role.TEACHER:
                self.assertIn(res.status_code, (200, 403, 404), f'{code}: {res.status_code} {res.data}')
            else:
                self.assertEqual(res.status_code, 200, f'{code}: {res.status_code} {res.data}')

    def test_parent_cannot_edit(self):
        self._make_plan(n=1, total='1000.00')
        parent_role = Role.objects.get_or_create(code=Role.PARENT, defaults={'name': 'Parent'})[0]
        parent = User.objects.create_user(username='p', password='pw', role=parent_role, branch=self.branch)
        res = self._update(self._update_payload(self._rows(n=1, total='1000.00')), actor=parent)
        self.assertEqual(res.status_code, 403, res.data)

    def test_cross_branch_cannot_edit(self):
        self._make_plan(n=1, total='1000.00')
        other_rec = User.objects.create_user(username='recB', password='pw', role=self.reception_role, branch=self.other)
        res = self._update(self._update_payload(self._rows(n=1, total='1000.00')), actor=other_rec)
        self.assertIn(res.status_code, (403, 404), res.data)

    def test_plan_created_by_other_staff_editable(self):
        other = User.objects.create_user(username='rec2', password='pw', role=self.reception_role, branch=self.branch)
        self._make_plan(created_by=other, n=1, total='1000.00')
        res = self._update(self._update_payload(self._rows(n=2, total='1000.00')))
        self.assertEqual(res.status_code, 200, res.data)

    def test_payment_refund_receipt_permissions_separate(self):
        self._make_plan(n=1, total='1000.00')
        teacher_role = Role.objects.get_or_create(code=Role.TEACHER, defaults={'name': 'Teacher'})[0]
        teacher = User.objects.create_user(username='t', password='pw', role=teacher_role, branch=self.branch)
        self.client.force_authenticate(teacher)
        # schedule edit may work for a visible student, but payment write is separate
        pay = self.client.post('/api/v1/finance/payments/record-payment/', {
            'student_id': self._student_id(), 'amount': '10', 'payment_mode': 'UPI',
        }, format='json')
        self.assertEqual(pay.status_code, 403, pay.data)


class ScheduleValidationTests(ScheduleBase):
    def test_valid_edit_reconciles(self):
        self._make_plan(n=2)
        res = self._update(self._update_payload(self._rows(n=3, total='1000.00', start_offset=15)))
        self.assertEqual(res.status_code, 200, res.data)
        plan = StudentFeePlan.objects.get(student=self.student_user, is_deleted=False)
        self.assertEqual(plan.num_installments, 3)
        self.assertEqual(plan.total_amount, Decimal('1000.00'))
        self.assertEqual(Installment.objects.filter(student=self.student_user, is_deleted=False).count(), 3)
        self.assertEqual(sum(i.amount for i in Installment.objects.filter(student=self.student_user, is_deleted=False)), Decimal('1000.00'))

    def test_at_least_one_row(self):
        res = self._update(self._update_payload([], num=0))
        self.assertEqual(res.status_code, 400, res.data)

    def test_count_matches_rows(self):
        rows = self._rows(n=2, total='1000.00')
        res = self._update(self._update_payload(rows, num=3))
        self.assertEqual(res.status_code, 400, res.data)

    def test_chronological_due_dates(self):
        rows = [
            {'amount': '500', 'due_date': (self.today + timedelta(days=30)).isoformat()},
            {'amount': '500', 'due_date': self.today.isoformat()},
        ]
        res = self._update(self._update_payload(rows))
        self.assertEqual(res.status_code, 400, res.data)

    def test_non_negative_amounts(self):
        rows = [{'amount': '-1', 'due_date': self.today.isoformat()}, {'amount': '1001', 'due_date': (self.today + timedelta(days=30)).isoformat()}]
        res = self._update(self._update_payload(rows))
        self.assertEqual(res.status_code, 400, res.data)

    def test_currency_precision(self):
        rows = [
            {'amount': '0.001', 'due_date': self.today.isoformat()},
            {'amount': '999.999', 'due_date': (self.today + timedelta(days=30)).isoformat()},
        ]
        res = self._update(self._update_payload(rows))
        self.assertEqual(res.status_code, 400, res.data)

    def test_total_reconciles_exactly_to_agreed_fee(self):
        rows = self._rows(n=2, total='999.00')
        res = self._update(self._update_payload(rows))
        self.assertEqual(res.status_code, 400, res.data)
        # nothing changed
        self.assertEqual(Installment.objects.filter(student=self.student_user, is_deleted=False).count(), 0)

    def test_invalid_edit_is_atomic(self):
        self._make_plan(n=2)
        before = Installment.objects.filter(student=self.student_user, is_deleted=False).count()
        bad = self._rows(n=2, total='1000.00')
        bad[0]['amount'] = '1'  # breaks reconciliation
        res = self._update(self._update_payload(bad))
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(Installment.objects.filter(student=self.student_user, is_deleted=False).count(), before)
        plan = StudentFeePlan.objects.get(student=self.student_user, is_deleted=False)
        self.assertEqual(plan.total_amount, Decimal('1000.00'))

    def test_agreed_fee_target(self):
        self.profile.agreed_fee = Decimal('2000.00')
        self.profile.save()
        res = self._update(self._update_payload(self._rows(n=2, total='1000.00')))
        self.assertEqual(res.status_code, 400, res.data)  # scheduled must equal agreed 2000


class SchedulePartiallyPaidTests(ScheduleBase):
    def setUp(self):
        super().setUp()
        self.plan = self._make_plan(n=2)
        self.insts = list(Installment.objects.filter(fee_plan=self.plan).order_by('due_date'))
        # partial payment on first installment + receipt
        self.payment, self.receipt = FinanceService.record_payment(
            student_user=self.student_user, amount=Decimal('200.00'), payment_mode='UPI',
            installment_id=str(self.insts[0].pk), actor=self.reception, recorded_by=self.reception,
        )
        self.insts[0].refresh_from_db()
        self.assertEqual(self.insts[0].status, 'PARTIALLY_PAID')

    def test_partially_paid_row_not_dropped(self):
        # try 1-row schedule dropping the paid row
        rows = [{'id': str(self.insts[1].pk), 'amount': '1000.00', 'due_date': (self.today + timedelta(days=60)).isoformat()}]
        res = self._update(self._update_payload(rows, num=1))
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn('paid', (res.data.get('message') or str(res.data)).lower())
        # paid row + payment intact
        self.assertTrue(Installment.objects.filter(pk=self.insts[0].pk, is_deleted=False).exists())
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk).exists())
        self.assertTrue(Receipt.objects.filter(pk=self.receipt.pk).exists())

    def test_partially_paid_amount_not_reduced_below_paid(self):
        rows = [
            {'id': str(self.insts[0].pk), 'amount': '100.00', 'due_date': self.insts[0].due_date.isoformat()},  # paid 200!
            {'id': str(self.insts[1].pk), 'amount': '900.00', 'due_date': self.insts[1].due_date.isoformat()},
        ]
        res = self._update(self._update_payload(rows, num=2))
        self.assertEqual(res.status_code, 400, res.data)
        self.insts[0].refresh_from_db()
        self.assertEqual(self.insts[0].amount, Decimal('500.00'))

    def test_partially_paid_safe_revision_preserves_history(self):
        # reduce unpaid second row + keep paid first row amount >= paid; total still 1000
        rows = [
            {'id': str(self.insts[0].pk), 'amount': '500.00', 'due_date': self.insts[0].due_date.isoformat()},
            {'id': str(self.insts[1].pk), 'amount': '500.00', 'due_date': self.insts[1].due_date.isoformat()},
        ]
        # change due date of paid row (safe) + adjust nothing else
        rows[0]['due_date'] = (self.today + timedelta(days=5)).isoformat()
        res = self._update(self._update_payload(rows, num=2))
        self.assertEqual(res.status_code, 200, res.data)
        # payment + receipt preserved
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk, is_deleted=False).exists())
        self.assertTrue(Receipt.objects.filter(pk=self.receipt.pk).exists())
        paid = FinanceService.installment_paid_amount(Installment.objects.get(pk=self.insts[0].pk))
        self.assertEqual(paid, Decimal('200.00'))
        # no refund touched
        self.assertEqual(Refund.objects.count(), 0)
        # derived summary coherent
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['total_paid'], '200.00')
        self.assertEqual(summary['billed_total'], '1000.00')
        self.assertEqual(summary['pending_balance'], '800.00')
        self.assertEqual(Decimal(summary['pending_balance']) + Decimal(summary['total_paid']), Decimal('1000.00'))
        # installment statuses coherent
        i1 = Installment.objects.get(pk=self.insts[0].pk)
        self.assertEqual(i1.status, 'PARTIALLY_PAID')

    def test_no_hard_delete_financial_history(self):
        rows = [{'id': str(self.insts[0].pk), 'amount': '1000.00', 'due_date': self.insts[0].due_date.isoformat()}]
        res = self._update(self._update_payload(rows, num=1))
        self.assertEqual(res.status_code, 200, res.data)
        # paid row kept; unpaid extra soft-deleted, NOT hard-deleted; payment intact
        self.assertEqual(Installment.objects.filter(student=self.student_user).count(), 2)
        self.assertTrue(Installment.objects.filter(pk=self.insts[0].pk, is_deleted=False).exists())
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk).exists())


class ScheduleLegacyAndNoPlanTests(ScheduleBase):
    def test_student_without_per_student_plan_can_create_schedule(self):
        # no fee plan at all
        res = self._update(self._update_payload(self._rows(n=4, total='1000.00', start_offset=7)))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(StudentFeePlan.objects.filter(student=self.student_user, is_deleted=False).exists())
        self.assertEqual(Installment.objects.filter(student=self.student_user, is_deleted=False).count(), 4)

    def test_legacy_course_level_schedule_supported(self):
        fs = FeeStructure.objects.create(course=self.course, total_amount=1000, deposit_amount=200, num_installments=2)
        # legacy rows: fee_structure set, fee_plan NULL. scheduled 1000 == agreed
        Installment.objects.create(student=self.student_user, fee_structure=fs, installment_number=1, due_date=self.today + timedelta(days=10), amount=Decimal('400.00'))
        Installment.objects.create(student=self.student_user, fee_structure=fs, installment_number=2, due_date=self.today + timedelta(days=40), amount=Decimal('600.00'))
        # visible in schedule
        res = self.client.get('/api/v1/finance/installments/', {'student_id': self._student_id()})
        self.assertEqual(len(res.data['results'] if isinstance(res.data, dict) and 'results' in res.data else res.data), 2)
        # edit -> coherent per-student plan; legacy rows preserved (not hard-deleted)
        before_count = Installment.objects.filter(student=self.student_user).count()
        edit = self._update(self._update_payload(self._rows(n=2, total='1000.00')))
        self.assertEqual(edit.status_code, 200, edit.data)
        self.assertGreaterEqual(Installment.objects.filter(student=self.student_user).count(), before_count)
        plan = StudentFeePlan.objects.get(student=self.student_user, is_deleted=False)
        self.assertEqual(plan.total_amount, Decimal('1000.00'))
        self.assertEqual(sum(i.amount for i in Installment.objects.filter(student=self.student_user, is_deleted=False)), Decimal('1000.00'))

    def test_next_due_and_pending_updated_after_edit(self):
        self._make_plan(n=1, total='1000.00')
        new_due = (self.today + timedelta(days=99)).isoformat()
        rows = [{'amount': '1000.00', 'due_date': new_due}]
        res = self._update(self._update_payload(rows, num=1))
        self.assertEqual(res.status_code, 200, res.data)
        summary = FinanceService.student_fee_summary(self.student_user)
        self.assertEqual(summary['next_due_date'], new_due)
        self.assertEqual(summary['pending_balance'], '1000.00')

    def test_audit_recorded_with_actor(self):
        self._make_plan(n=1, total='1000.00')
        res = self._update(self._update_payload(self._rows(n=2, total='1000.00')))
        self.assertEqual(res.status_code, 200, res.data)
        log = AuditLog.objects.filter(model_name='StudentFeePlan').order_by('-timestamp').first()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor, self.reception)
        self.assertIsNotNone(log.timestamp)
