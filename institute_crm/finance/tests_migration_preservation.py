"""Real migration test: legacy fee-adjustment preservation + column drop.

Applies migrations up to the pre-change state, seeds a student with legacy
discount/concession/scholarship + payments, then applies the preservation +
column-drop migrations and verifies nothing owed changed and nothing was lost.
"""
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from accounts.models import Role, User
from finance.models import LegacyFeeAdjustment, Payment


class LegacyFeeAdjustmentMigrationTests(TransactionTestCase):
    """Run the actual finance.0003 + users_profiles.0010 migrations."""

    def test_data_preserved_and_columns_dropped(self):
        def restore_migrations():
            restore_executor = MigrationExecutor(connection)
            restore_executor.loader.build_graph()
            restore_executor.migrate(restore_executor.loader.graph.leaf_nodes())

        self.addCleanup(restore_migrations)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()

        # rewind to BEFORE preservation + column-drop (legacy columns restored)
        executor.migrate([
            ('users_profiles', '0009_backfill_admission_status'),
            ('finance', '0002_payment_amount_updated_at_payment_amount_updated_by_and_more'),
        ])

        # seed a legacy student + payment using raw SQL for the dropped columns
        role, _ = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        user = User.objects.create_user(username='legacy', email='l@x.com', password='pw', role=role)

        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO users_profiles_studentprofile "
                "(reg_no, user_id, dob, gender, documents_url, admission_status, "
                " agreed_fee, discount_amount, concession_amount, scholarship_amount, "
                " fee_notes, is_deleted, created_at, updated_at, version) "
                "VALUES (%s, %s, NULL, 'MALE', '[]', 'ACTIVE', %s, %s, %s, %s, %s, false, now(), now(), 1)",
                ['R-LEGACY', str(user.pk), '100000.00', '5000.00', '2000.00', '3000.00', 'legacy adjustment'],
            )
        Payment.objects.create(student=user, amount=Decimal('10000.00'), payment_mode='CASH', reference_number='R-LEGACY-1')

        # apply preservation + column drop
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([
            ('finance', '0003_preserve_legacy_fee_adjustments'),
            ('users_profiles', '0010_remove_studentprofile_concession_amount_and_more'),
        ])

        # 1. legacy columns dropped from the table
        with connection.cursor() as cur:
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='users_profiles_studentprofile'"
            )
            columns = {row[0] for row in cur.fetchall()}
        for dropped in ('discount_amount', 'concession_amount', 'scholarship_amount'):
            self.assertNotIn(dropped, columns)
        self.assertIn('agreed_fee', columns)

        # 2. finance-owned snapshot preserves history
        snap = LegacyFeeAdjustment.objects.get(student_id=user.pk)
        self.assertEqual(snap.original_agreed_fee, Decimal('100000.00'))
        self.assertEqual(snap.discount_amount, Decimal('5000.00'))
        self.assertEqual(snap.concession_amount, Decimal('2000.00'))
        self.assertEqual(snap.scholarship_amount, Decimal('3000.00'))
        self.assertEqual(snap.effective_billed_fee, Decimal('90000.00'))
        self.assertEqual(snap.total_paid_snapshot, Decimal('10000.00'))
        self.assertEqual(snap.pending_balance_snapshot, Decimal('80000.00'))
        self.assertEqual(snap.note, 'legacy adjustment')

        # 3. amount owed unchanged: agreed_fee re-pointed to effective billed; payment intact
        with connection.cursor() as cur:
            cur.execute("SELECT agreed_fee FROM users_profiles_studentprofile WHERE user_id=%s", [str(user.pk)])
            agreed = cur.fetchone()[0]
        self.assertEqual(Decimal(str(agreed)), Decimal('90000.00'))
        self.assertEqual(Payment.objects.get(reference_number='R-LEGACY-1').amount, Decimal('10000.00'))

        # 4. no cached computed totals added to the profile table
        for forbidden in ('net_fee', 'total_paid', 'fees_paid', 'pending_balance', 'outstanding_balance'):
            self.assertNotIn(forbidden, columns)
