"""Data-preservation test for the legacy fee-adjustment migration."""
from decimal import Decimal
from importlib import import_module

from django.test import SimpleTestCase

migration_module = import_module('finance.migrations.0003_preserve_legacy_fee_adjustments')
from finance.services.finance_service import compute_legacy_snapshot

ZERO = Decimal('0.00')


class ComputeLegacySnapshotTests(SimpleTestCase):
    def test_effective_billed_and_pending_unchanged(self):
        snap = compute_legacy_snapshot(
            agreed_fee='100000.00', discount_amount='5000.00', concession_amount='2000.00',
            scholarship_amount='3000.00', payments_total='10000.00', refunds_total='0', scheduled_total='0',
        )
        # effective billed = 100000 - 5000 - 2000 - 3000 = 90000; pending = 90000-10000
        self.assertEqual(snap['effective_billed_fee'], Decimal('90000.00'))
        self.assertEqual(snap['billed_total'], Decimal('90000.00'))
        self.assertEqual(snap['pending_balance'], Decimal('80000.00'))
        self.assertTrue(snap['repoint_agreed_fee'])

    def test_scheduled_total_takes_precedence_and_is_left_intact(self):
        snap = compute_legacy_snapshot(
            agreed_fee='100000.00', discount_amount='5000.00', scheduled_total='90000.00', payments_total='0',
        )
        self.assertEqual(snap['effective_billed_fee'], Decimal('95000.00'))  # computed but scheduled wins
        self.assertEqual(snap['billed_total'], Decimal('90000.00'))
        self.assertEqual(snap['pending_balance'], Decimal('90000.00'))
        self.assertFalse(snap['repoint_agreed_fee'])  # don't touch agreed when scheduled

    def test_approved_refunds_counted_in_paid(self):
        snap = compute_legacy_snapshot(agreed_fee='1000', payments_total='500', refunds_total='100')
        self.assertEqual(snap['total_paid'], Decimal('400.00'))
        self.assertEqual(snap['pending_balance'], Decimal('600.00'))

    def test_zero_floor_pending(self):
        snap = compute_legacy_snapshot(agreed_fee='100', payments_total='10000')
        self.assertEqual(snap['pending_balance'], ZERO)

    def test_effective_fee_zero_floor(self):
        snap = compute_legacy_snapshot(agreed_fee='100', discount_amount='5000')
        self.assertEqual(snap['effective_billed_fee'], ZERO)

    def test_migration_remove_field_operations(self):
        # The users_profiles migration drops exactly the three legacy columns.
        removal = import_module('users_profiles.migrations.0010_remove_studentprofile_concession_amount_and_more')
        dropped = {op.name for op in removal.Migration.operations if op.__class__.__name__ == 'RemoveField'}
        self.assertEqual(dropped, {'discount_amount', 'concession_amount', 'scholarship_amount'})
        # dependency ordering: preservation runs before column drop
        self.assertIn(('finance', '0003_preserve_legacy_fee_adjustments'), removal.Migration.dependencies)
