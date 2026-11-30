"""Preserve each student's effective billed fee + pending balance before dropping
legacy per-student fee-adjustment columns.

Before ``users_profiles.StudentProfile.discount_amount`` /
``concession_amount`` / ``scholarship_amount`` are removed, this migration:

1. Snapshots every existing student's legacy fee adjustments into the
   finance-owned :class:`finance.LegacyFeeAdjustment` model (nothing silently
   discarded), including ``effective_billed_fee`` =
   ``max(agreed_fee - discount - concession - scholarship, 0)`` and a
   ``pending_balance_snapshot``.
2. Re-points ``StudentProfile.agreed_fee`` to ``effective_billed_fee`` **only
   where no live installment schedule overrides it**, so the billed amount and
   pending balance are provably unchanged (scheduled totals take precedence and
   are left intact). Payments, refunds, receipts and installment schedules are
   not modified.

Fee totals remain *derived*; nothing cached on the student profile is added.
"""
from decimal import Decimal

from django.db import migrations

ZERO = Decimal('0.00')
CENT = Decimal('0.01')


def _d(value) -> Decimal:
    try:
        return Decimal(str(value or 0)).quantize(CENT)
    except Exception:
        return ZERO


def preserve_legacy_fee_adjustments(apps, schema_editor):
    StudentProfile = apps.get_model('users_profiles', 'StudentProfile')
    Payment = apps.get_model('finance', 'Payment')
    Refund = apps.get_model('finance', 'Refund')
    Installment = apps.get_model('finance', 'Installment')
    LegacyFeeAdjustment = apps.get_model('finance', 'LegacyFeeAdjustment')

    db_alias = schema_editor.connection.alias

    for profile in StudentProfile.objects.using(db_alias).all():
        agreed = _d(profile.agreed_fee)
        discount = _d(getattr(profile, 'discount_amount', 0))
        concession = _d(getattr(profile, 'concession_amount', 0))
        scholarship = _d(getattr(profile, 'scholarship_amount', 0))
        effective = max(agreed - discount - concession - scholarship, ZERO)

        student_id = profile.user_id

        payments_total = sum(
            (_d(p.amount) for p in Payment.objects.using(db_alias).filter(student_id=student_id, is_deleted=False)),
            ZERO,
        )
        refunds_total = sum(
            (_d(r.amount) for r in Refund.objects.using(db_alias).filter(
                student_id=student_id, is_deleted=False, status='APPROVED')),
            ZERO,
        )
        total_paid = payments_total - refunds_total

        scheduled_total = sum(
            (_d(i.amount) for i in Installment.objects.using(db_alias).filter(
                student_id=student_id, is_deleted=False)),
            ZERO,
        )
        billed_total = scheduled_total if scheduled_total > ZERO else effective
        pending_balance = max(billed_total - total_paid, ZERO)

        LegacyFeeAdjustment.objects.using(db_alias).create(
            student_id=student_id,
            reg_no=profile.reg_no or '',
            original_agreed_fee=agreed,
            discount_amount=discount,
            concession_amount=concession,
            scholarship_amount=scholarship,
            effective_billed_fee=effective,
            scheduled_total=scheduled_total,
            billed_total=billed_total,
            total_paid_snapshot=total_paid,
            pending_balance_snapshot=pending_balance,
            note=(getattr(profile, 'fee_notes', None) or None),
        )

        # Preserve billed amount: only re-point agreed_fee when nothing scheduled
        # overrides it, and only when legacy adjustments changed the effective
        # billed amount. Amount owed cannot change.
        if scheduled_total <= ZERO and effective != agreed:
            profile.agreed_fee = effective
            profile.save(update_fields=['agreed_fee'])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('finance', '0002_payment_amount_updated_at_payment_amount_updated_by_and_more'),
        ('users_profiles', '0009_backfill_admission_status'),
    ]
    operations = [
        migrations.RunPython(preserve_legacy_fee_adjustments, noop),
    ]
