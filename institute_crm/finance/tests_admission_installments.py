"""Admission + installment plan: atomic creation, validation, finance API coherence."""
from datetime import date, timedelta
from decimal import Decimal

from rest_framework.test import APITestCase

from accounts.models import Branch, Role, User
from finance.models import Installment, StudentFeePlan
from users_profiles.models import StudentProfile


class AdmissionInstallmentPlanTests(APITestCase):
    def setUp(self):
        self.reception_role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        self.branch = Branch.objects.create(code='A', name='A', city='X', address='A', phone='1', email='a@x.com')
        self.reception = User.objects.create_user(username='rec', password='pw', role=self.reception_role, branch=self.branch)
        self.client.force_authenticate(self.reception)
        self.today = date.today()

    def _schedule(self, total='10000.00', n=4):
        per = (Decimal(total) / n).quantize(Decimal('0.01'))
        rows = [{'due_date': (self.today + timedelta(days=30 * (i + 1))).isoformat(), 'amount': str(per)} for i in range(n - 1)]
        rows.append({'due_date': (self.today + timedelta(days=30 * n)).isoformat(), 'amount': str(Decimal(total) - per * (n - 1))})
        return rows

    def _payload(self, **overrides):
        p = {
            'first_name': 'Asha', 'email': 'asha@x.com', 'branch': str(self.branch.pk),
            'agreed_fee': '10000.00',
            'num_installments': 4,
            'installments': self._schedule(total='10000.00', n=4),
        }
        p.update(overrides)
        return p

    def test_reception_creates_custom_installment_plan_atomically(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', self._payload(), format='json')
        self.assertEqual(res.status_code, 201, res.data)
        user_id = res.data['user']['id']
        plan = StudentFeePlan.objects.get(student_id=user_id)
        self.assertEqual(plan.total_amount, Decimal('10000.00'))
        self.assertEqual(plan.num_installments, 4)
        insts = Installment.objects.filter(fee_plan=plan)
        self.assertEqual(insts.count(), 4)
        self.assertEqual(sum(i.amount for i in insts), Decimal('10000.00'))
        self.assertEqual(StudentProfile.objects.filter(user_id=user_id).count(), 1)
        # visible through finance APIs
        list_res = self.client.get('/api/v1/finance/installments/', {'student_id': user_id})
        self.assertEqual(list_res.status_code, 200)
        rows = list_res.data.get('results', list_res.data) if isinstance(list_res.data, dict) else list_res.data
        self.assertEqual(len(rows), 4)
        summary = self.client.get('/api/v1/finance/installments/student-summary/', {'student_id': user_id})
        self.assertEqual(summary.data['scheduled_total'], '10000.00')
        self.assertEqual(summary.data['pending_balance'], '10000.00')

    def test_single_payment_plan(self):
        schedule = [{'due_date': (self.today + timedelta(days=30)).isoformat(), 'amount': '10000.00'}]
        res = self.client.post('/api/v1/accounts/users/create-student/', self._payload(num_installments=1, installments=schedule), format='json')
        self.assertEqual(res.status_code, 201, res.data)
        plan = StudentFeePlan.objects.get(student_id=res.data['user']['id'])
        self.assertEqual(plan.num_installments, 1)
        self.assertEqual(Installment.objects.filter(fee_plan=plan).count(), 1)

    def test_failed_schedule_rolls_back_admission_atomically(self):
        bad = self._schedule(total='10000.00', n=4)
        bad[0]['amount'] = '1.00'  # breaks reconciliation
        res = self.client.post('/api/v1/accounts/users/create-student/', self._payload(installments=bad), format='json')
        self.assertEqual(res.status_code, 400, res.data)
        # no partially admitted student
        self.assertEqual(StudentProfile.objects.count(), 0)
        self.assertEqual(User.objects.filter(username__startswith='asha').count(), 0)
        self.assertEqual(StudentFeePlan.objects.count(), 0)
        self.assertEqual(Installment.objects.count(), 0)

    def test_rejects_count_mismatch(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', self._payload(num_installments=2), format='json')
        self.assertEqual(res.status_code, 400, res.data)

    def test_rejects_out_of_order_dates(self):
        sched = self._schedule(total='10000.00', n=4)
        sched[1], sched[2] = sched[2], sched[1]
        res = self.client.post('/api/v1/accounts/users/create-student/', self._payload(installments=sched), format='json')
        self.assertEqual(res.status_code, 400, res.data)

    def test_admission_without_schedule_still_works(self):
        p = self._payload()
        p.pop('num_installments'); p.pop('installments')
        res = self.client.post('/api/v1/accounts/users/create-student/', p, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(StudentFeePlan.objects.count(), 0)
