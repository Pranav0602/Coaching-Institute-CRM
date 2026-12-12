from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from finance.models import Installment, Payment, StudentFeePlan
from finance.services.finance_service import FinanceService
from users_profiles.models import StudentProfile
from users_profiles.serializers import StudentProfileSerializer


class PendingFeeReconciliationTests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            code='FEE', name='Fee', city='X', address='X', phone='1', email='fee@x.com',
        )
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        self.actor = User.objects.create_user(
            username='fee_receptionist', password='Str0ngPass!23', role=self.reception_role, branch=self.branch,
        )
        self.client.force_authenticate(self.actor)
        self.seq = 0

    def _create_student(self, **overrides):
        self.seq += 1
        payload = {
            'first_name': 'Fee',
            'last_name': f'Student{self.seq}',
            'email': f'fee-student-{self.seq}@x.com',
            'branch': str(self.branch.pk),
            'reg_no': f'FEE-{self.seq}',
            'agreed_fee': '10000.00',
        }
        payload.update(overrides)
        res = self.client.post('/api/v1/accounts/users/create-student/', payload, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res

    def _student(self, user_id):
        return User.objects.select_related('student_profile').get(pk=user_id)

    def _summaries(self, student):
        single = FinanceService.student_fee_summary(student)
        bulk = FinanceService.bulk_student_fee_summaries([student.pk])[str(student.pk)]
        return single, bulk

    def assert_money(self, summary, *, agreed='10000.00', paid='0.00', pending='10000.00', billed='10000.00'):
        self.assertEqual(Decimal(summary['agreed_fee']), Decimal(agreed))
        self.assertEqual(Decimal(summary['billed_total']), Decimal(billed))
        self.assertEqual(Decimal(summary['total_paid']), Decimal(paid))
        self.assertEqual(Decimal(summary['fees_paid']), Decimal(paid))
        self.assertEqual(Decimal(summary['pending_balance']), Decimal(pending))
        self.assertEqual(Decimal(summary['outstanding_balance']), Decimal(pending))
        self.assertEqual(Decimal(summary['pending_balance']), max(Decimal(summary['billed_total']) - Decimal(summary['total_paid']), Decimal('0')))

    def assert_single_and_bulk(self, student, **money):
        single, bulk = self._summaries(student)
        self.assert_money(single, **money)
        self.assert_money(bulk, **money)
        for key in (
            'agreed_fee', 'billed_total', 'scheduled_total', 'total_paid', 'fees_paid',
            'pending_balance', 'outstanding_balance', 'next_due_date', 'next_due', 'fee_status',
        ):
            self.assertEqual(single[key], bulk[key], key)
        serialized = StudentProfileSerializer(student.student_profile).data
        self.assertEqual(Decimal(serialized['agreed_fee']), Decimal(money.get('agreed', '10000.00')))
        self.assertEqual(Decimal(serialized['total_paid']), Decimal(money.get('paid', '0.00')))
        self.assertEqual(Decimal(serialized['pending_balance']), Decimal(money.get('pending', '10000.00')))
        self.assertEqual(Decimal(serialized['fee_summary']['pending_balance']), Decimal(money.get('pending', '10000.00')))

    def test_admission_zero_down_no_schedule(self):
        res = self._create_student()
        student = self._student(res.data['user']['id'])
        profile_payload = res.data['student_profile']
        self.assertEqual(Decimal(profile_payload['agreed_fee']), Decimal('10000.00'))
        self.assertEqual(Decimal(profile_payload['total_paid']), Decimal('0.00'))
        self.assertEqual(Decimal(profile_payload['pending_balance']), Decimal('10000.00'))
        self.assert_single_and_bulk(student)
        self.assertFalse(StudentFeePlan.objects.filter(student=student, is_deleted=False).exists())

    def test_admission_zero_down_auto_generated_schedule(self):
        res = self._create_student(installment_duration='MONTHLY', first_payment_date='2026-01-10')
        student = self._student(res.data['user']['id'])
        plan = StudentFeePlan.objects.get(student=student, is_deleted=False)
        self.assertEqual(plan.total_amount, Decimal('10000.00'))
        self.assertEqual(plan.down_payment, Decimal('0.00'))
        scheduled_total = sum((i.amount for i in Installment.objects.filter(student=student, is_deleted=False)), Decimal('0.00'))
        self.assertEqual(scheduled_total, Decimal('10000.00'))
        self.assert_single_and_bulk(student)

    def test_admission_zero_down_explicit_schedule(self):
        schedule = [
            {'due_date': '2026-02-10', 'amount': '2500.00'},
            {'due_date': '2026-03-10', 'amount': '2500.00'},
            {'due_date': '2026-04-10', 'amount': '5000.00'},
        ]
        res = self._create_student(installments=schedule, num_installments=3)
        student = self._student(res.data['user']['id'])
        self.assert_single_and_bulk(student)

    def test_admission_partial_down_payment_auto_and_explicit_schedule(self):
        res = self._create_student(down_payment='2500.00', installment_duration='MONTHLY')
        student = self._student(res.data['user']['id'])
        self.assert_single_and_bulk(student, paid='2500.00', pending='7500.00')
        payment = Payment.objects.get(student=student, is_deleted=False)
        self.assertEqual(payment.amount, Decimal('2500.00'))
        self.assertEqual(StudentFeePlan.objects.get(student=student).down_payment, Decimal('2500.00'))

        schedule = [
            {'due_date': '2026-02-10', 'amount': '2500.00'},
            {'due_date': '2026-03-10', 'amount': '5000.00'},
        ]
        res2 = self._create_student(down_payment='2500.00', installments=schedule, num_installments=2)
        student2 = self._student(res2.data['user']['id'])
        self.assert_single_and_bulk(student2, paid='2500.00', pending='7500.00')

    def test_admission_full_upfront_payment_zero_remaining_installments(self):
        res = self._create_student(down_payment='10000.00', num_installments=1, installments=[])
        student = self._student(res.data['user']['id'])
        self.assert_single_and_bulk(student, paid='10000.00', pending='0.00')
        plan = StudentFeePlan.objects.get(student=student, is_deleted=False)
        self.assertEqual(plan.down_payment, Decimal('10000.00'))
        self.assertEqual(plan.num_installments, 0)
        self.assertFalse(Installment.objects.filter(student=student, is_deleted=False).exists())

    def test_full_upfront_without_explicit_installments_key(self):
        res = self._create_student(down_payment='10000.00')
        student = self._student(res.data['user']['id'])
        self.assert_single_and_bulk(student, paid='10000.00', pending='0.00')

    def test_subsequent_linked_unlinked_payments_and_approved_refunds_net_once(self):
        res = self._create_student(down_payment='2500.00', installment_duration='MONTHLY')
        student = self._student(res.data['user']['id'])
        first_installment = Installment.objects.filter(student=student, is_deleted=False).order_by('due_date').first()

        with patch('finance.services.finance_service.notification_service.send_email'):
            FinanceService.record_payment(student, Decimal('1000.00'), 'UPI', recorded_by=self.actor, enforce_permissions=False)
            FinanceService.record_payment(
                student, Decimal('1500.00'), 'CASH', recorded_by=self.actor, enforce_permissions=False,
                installment_id=str(first_installment.pk),
            )
        self.assert_single_and_bulk(student, paid='5000.00', pending='5000.00')

        refund = FinanceService.process_refund(
            self.actor, student, 500.00, 'correction', installment_id=str(first_installment.pk),
        )
        FinanceService.set_refund_status(self.actor, refund, 'APPROVED')
        self.assert_single_and_bulk(student, paid='4500.00', pending='5500.00')

        unlinked_refund = FinanceService.process_refund(self.actor, student, 250.00, 'credit')
        FinanceService.set_refund_status(self.actor, unlinked_refund, 'APPROVED')
        self.assert_single_and_bulk(student, paid='4250.00', pending='5750.00')

    def test_pending_never_goes_negative(self):
        res = self._create_student()
        student = self._student(res.data['user']['id'])
        with patch('finance.services.finance_service.notification_service.send_email'):
            FinanceService.record_payment(student, Decimal('12000.00'), 'CASH', recorded_by=self.actor, enforce_permissions=False)
        self.assert_single_and_bulk(student, paid='12000.00', pending='0.00')

    def test_patch_agreed_fee_keeps_profile_plan_and_pending_synchronized(self):
        res = self._create_student(agreed_fee='10000.00', down_payment='2000.00', installment_duration='MONTHLY')
        student = self._student(res.data['user']['id'])
        profile = StudentProfile.objects.get(user=student)

        patch_res = self.client.patch(
            f'/api/v1/profiles/students/{profile.reg_no}/',
            {'agreed_fee': '12000.00'},
            format='json',
        )
        self.assertEqual(patch_res.status_code, 200, patch_res.data)
        profile.refresh_from_db()
        plan = StudentFeePlan.objects.get(student=student, is_deleted=False)
        scheduled = sum((i.amount for i in Installment.objects.filter(student=student, is_deleted=False)), Decimal('0.00'))
        self.assertEqual(profile.agreed_fee, Decimal('12000.00'))
        self.assertEqual(plan.total_amount, Decimal('12000.00'))
        self.assertEqual(scheduled + plan.down_payment, Decimal('12000.00'))
        student.student_profile.refresh_from_db()
        self.assert_single_and_bulk(
            student, agreed='12000.00', paid='2000.00', pending='10000.00', billed='12000.00',
        )
        self.assertEqual(Decimal(patch_res.data['total_paid']), Decimal('2000.00'))
        self.assertEqual(Decimal(patch_res.data['pending_balance']), Decimal('10000.00'))
