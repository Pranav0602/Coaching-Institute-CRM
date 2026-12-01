"""
Finance & Receipt Service Layer
Handles payment processing, installment tracking, fee structures, refunds, and receipt generation.

Derived-value contract (nothing cached on the student profile)
-------------------------------------------------------------
* **fees paid** (`total_paid`) = Σ non-deleted `Payment.amount` − Σ approved,
  non-deleted `Refund.amount`.  (A receipt row never adds money; it is evidence
  of a payment. Payment amounts are never double counted with their receipt.)
* **billed** = Σ non-deleted installment `amount` when a schedule exists, else
  `StudentProfile.agreed_fee` (or the per-student `StudentFeePlan.total_amount`
  which equals the scheduled total).
* **pending_balance** = max(billed − fees paid, 0).  Zero floor.
* **next_due_date** = earliest `due_date` among installments with an unpaid
  remainder, when pending_balance > 0, else `None`.
* **installment status** recomputed after every payment / payment-edit /
  refund / schedule change: `PAID` when covered, `PARTIALLY_PAID` when partly
  covered, `OVERDUE` when not covered and past due, else `PENDING`. Partial +
  overdue keeps `PARTIALLY_PAID`; `overdue` is exposed separately.
"""
from __future__ import annotations

import uuid
import logging
from decimal import Decimal, InvalidOperation
from typing import Any
from django.db import transaction
from django.db.models import Q, QuerySet, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Role, User
from finance.models import (
    FeeStructure, FeeDiscount, Installment, Payment, Receipt, Refund, StudentFeePlan,
)
from aws_services.ses_sns_service import notification_service

ZERO = Decimal('0.00')
CENT = Decimal('0.01')

#: Fee-status vocabulary exposed by `student_fee_summary`.
FEE_STATUS_PAID = 'PAID'
FEE_STATUS_PENDING = 'PENDING'
FEE_STATUS_PARTIALLY_PAID = 'PARTIALLY_PAID'
FEE_STATUS_OVERDUE = 'OVERDUE'

#: Roles allowed to write financial data (payments, installment plans, ...).
#: Enforced on the API; branch isolation is applied in addition.
FINANCE_WRITE_ROLES = (
    Role.RECEPTIONIST,
    Role.BRANCH_ADMIN,
    Role.SUPER_ADMIN,
    Role.ACCOUNTANT,
)

logger = logging.getLogger('institute_crm.finance')


def _money(value) -> Decimal:
    try:
        return Decimal(str(value)).quantize(CENT)
    except (InvalidOperation, ValueError, TypeError):
        return ZERO


def _decimal_places(value: Decimal) -> int:
    """Number of fractional digits as written (e.g. 100.000 -> 3)."""
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < 0:
        return -exponent
    return 0


def compute_legacy_snapshot(
    *,
    agreed_fee,
    discount_amount=0,
    concession_amount=0,
    scholarship_amount=0,
    payments_total=0,
    refunds_total=0,
    scheduled_total=0,
) -> dict:
    """Pure computation used by the legacy-fee-adjustment data migration.

    Returns effective billed fee + pending balance snapshot. Billed =
    scheduled total when present, else effective billed; pending =
    max(billed - paid, 0). Matches :meth:`FinanceService.student_fee_summary`
    so migrating cannot change what a student owes.
    """
    agreed = _money(agreed_fee)
    discount = _money(discount_amount)
    concession = _money(concession_amount)
    scholarship = _money(scholarship_amount)
    effective = max(agreed - discount - concession - scholarship, ZERO)
    paid = _money(payments_total) - _money(refunds_total)
    scheduled = _money(scheduled_total)
    billed = scheduled if scheduled > ZERO else effective
    pending = max(billed - paid, ZERO)
    return {
        'effective_billed_fee': effective,
        'total_paid': paid,
        'scheduled_total': scheduled,
        'billed_total': billed,
        'pending_balance': pending,
        'repoint_agreed_fee': scheduled <= ZERO and effective != agreed,
    }


class FinanceService:
    # ----------------------------------------------------------------- scoping
    @staticmethod
    def assert_finance_writer(actor: User | None) -> None:
        """Role guard for any finance write. Super admins always pass."""
        from institute_crm.exceptions import PermissionDeniedError
        from institute_crm.scoping import assert_role

        if not (actor and getattr(actor, 'is_authenticated', False)):
            raise PermissionDeniedError('Authentication is required.', code='not_authenticated')
        assert_role(
            actor, FINANCE_WRITE_ROLES,
            message='Only receptionist or administrator roles can change financial records.',
        )

    @staticmethod
    def assert_student_in_scope(actor: User | None, student_user: User) -> None:
        """Cross-branch guard: the actor must share the student's branch."""
        from institute_crm.exceptions import PermissionDeniedError
        from institute_crm.scoping import assert_same_branch, is_global

        if is_global(actor):
            return
        own = getattr(actor, 'branch_id', None)
        if not own:
            raise PermissionDeniedError(
                'Your account is not assigned to a branch yet.', code='no_branch_assigned',
            )
        assert_same_branch(actor, getattr(student_user, 'branch_id', None))

    # ------------------------------------------------------------------- reads
    @staticmethod
    def filter_installments(
        actor: User,
        *,
        student_id: str | None = None,
        status: str | None = None,
    ) -> QuerySet[Installment]:
        qs = Installment.objects.filter(is_deleted=False).select_related(
            'student', 'student__branch', 'fee_structure', 'fee_structure__course', 'fee_plan'
        )

        if student_id:
            qs = qs.filter(student_id=student_id)
        if status:
            qs = qs.filter(status=status)

        # Unconditional branch scoping (fails closed); can only narrow.
        from institute_crm.scoping import is_global

        if not (actor and actor.is_authenticated):
            return qs.none()
        if not is_global(actor):
            role_code = actor.role.code if actor.role else None
            if role_code == Role.STUDENT:
                qs = qs.filter(student=actor)
            elif role_code == Role.PARENT:
                qs = qs.filter(student__student_profile__parent_links__parent__user=actor)
            else:
                branch_id = getattr(actor, 'branch_id', None)
                if not branch_id:
                    return qs.none()
                qs = qs.filter(student__branch_id=branch_id)
                # student-visibility boundary: only students the actor can access
                from users_profiles.services.profile_service import ProfileService

                visible_ids = list(
                    ProfileService.filter_students(actor).values_list('user_id', flat=True)
                )
                qs = qs.filter(student_id__in=visible_ids)

        return qs.order_by('due_date', 'installment_number')

    @staticmethod
    def filter_payments(
        actor: User,
        *,
        student_id: str | None = None,
    ) -> QuerySet[Payment]:
        qs = Payment.objects.filter(is_deleted=False).select_related(
            'student', 'installment', 'receipt', 'recorded_by', 'amount_updated_by'
        )

        if student_id:
            qs = qs.filter(student_id=student_id)

        from institute_crm.scoping import is_global

        if not (actor and actor.is_authenticated):
            return qs.none()
        if not is_global(actor):
            role_code = actor.role.code if actor.role else None
            if role_code == Role.STUDENT:
                qs = qs.filter(student=actor)
            elif role_code == Role.PARENT:
                qs = qs.filter(student__student_profile__parent_links__parent__user=actor)
            else:
                branch_id = getattr(actor, 'branch_id', None)
                if not branch_id:
                    return qs.none()
                qs = qs.filter(student__branch_id=branch_id)

        return qs.order_by('-payment_date')

    # ----------------------------------------------------------- reconciliation
    @staticmethod
    def _live_installments(student_user: User) -> list[Installment]:
        return list(
            Installment.objects.filter(student=student_user, is_deleted=False)
            .order_by('due_date', 'installment_number')
        )

    @staticmethod
    def installment_paid_amount(installment: Installment) -> Decimal:
        """Paid against one installment = Σ payments − Σ approved refunds on it."""
        payments = (
            Payment.objects.filter(installment=installment, is_deleted=False)
            .aggregate(total=Sum('amount'))['total'] or ZERO
        )
        refunds = (
            Refund.objects.filter(
                installment=installment, is_deleted=False, status='APPROVED',
            ).aggregate(total=Sum('amount'))['total'] or ZERO
        )
        return Decimal(str(payments)) - Decimal(str(refunds))

    @staticmethod
    def student_reconciliation(student_user: User) -> dict[str, Any]:
        """Unified reconciliation. Nothing cached; derived from live rows.

        per-installment paid = explicitly-linked payments − linked approved
        refunds, then *unallocated* total paid (and unallocated approved refunds)
        applied **FIFO** by due date to reduce remaining installment amounts.
        This keeps installment statuses, Fees Paid, Pending Balance and Next Due
        mutually coherent whether or not a payment names an installment.
        """
        installments = FinanceService._live_installments(student_user)
        payments_total = (
            Payment.objects.filter(student=student_user, is_deleted=False).aggregate(
                total=Sum('amount'))['total'] or ZERO
        )
        refunds_total = (
            Refund.objects.filter(student=student_user, is_deleted=False, status='APPROVED').aggregate(
                total=Sum('amount'))['total'] or ZERO
        )
        total_paid = Decimal(str(payments_total)) - Decimal(str(refunds_total))

        linked_paid = {i.pk: FinanceService.installment_paid_amount(i) for i in installments}
        sum_linked = sum(linked_paid.values(), ZERO)
        unlinked_pool = total_paid - sum_linked
        if unlinked_pool < ZERO:
            unlinked_pool = ZERO

        allocated = dict(linked_paid)
        remaining = {i.pk: max((i.amount or ZERO) - allocated[i.pk], ZERO) for i in installments}
        for i in installments:  # ordered by due_date, installment_number
            if unlinked_pool <= ZERO:
                break
            take = min(remaining[i.pk], unlinked_pool)
            if take > ZERO:
                allocated[i.pk] += take
                remaining[i.pk] -= take
                unlinked_pool -= take

        scheduled_total = sum((i.amount or ZERO for i in installments), ZERO)
        if scheduled_total > ZERO:
            billed_total = scheduled_total
        else:
            plan_total = (
                StudentFeePlan.objects.filter(student=student_user, is_deleted=False)
                .aggregate(total=Sum('total_amount'))['total'] or ZERO
            )
            plan_total = Decimal(str(plan_total))
            agreed = _money(getattr(getattr(student_user, 'student_profile', None), 'agreed_fee', 0))
            billed_total = plan_total if plan_total > ZERO else agreed
        pending_balance = max(billed_total - total_paid, ZERO)

        open_installments = [i for i in installments if remaining[i.pk] > ZERO]
        next_due_date = None
        if pending_balance > ZERO and open_installments:
            next_due_date = min((i.due_date for i in open_installments), default=None)

        return {
            'installments': installments,
            'allocated': allocated,
            'remaining': remaining,
            'total_paid': total_paid.quantize(CENT),
            'scheduled_total': scheduled_total,
            'billed_total': billed_total,
            'pending_balance': pending_balance,
            'next_due_date': next_due_date,
            'open_installments': open_installments,
        }

    @staticmethod
    def _status_for(installment: Installment, paid: Decimal, today) -> str:
        remaining = (installment.amount or ZERO) - paid
        if remaining <= ZERO:
            return Installment.STATUS_PAID
        if paid > ZERO:
            return Installment.STATUS_PARTIALLY_PAID
        if installment.due_date and installment.due_date < today:
            return Installment.STATUS_OVERDUE
        return Installment.STATUS_PENDING

    @staticmethod
    def reconcile_installment(installment: Installment) -> Installment:
        """Recompute + persist installment status (standalone; see reconcile_student)."""
        if installment is None:
            return installment
        paid = FinanceService.installment_paid_amount(installment)
        status = FinanceService._status_for(installment, paid, timezone.now().date())
        if installment.status != status:
            installment.status = status
            installment.save(update_fields=['status'])
        return installment

    @staticmethod
    @transaction.atomic
    def reconcile_student(student_user: User) -> None:
        """Recompute every installment status for a student (after any change)."""
        today = timezone.now().date()
        recon = FinanceService.student_reconciliation(student_user)
        for installment in recon['installments']:
            paid = recon['allocated'].get(installment.pk, ZERO)
            status = FinanceService._status_for(installment, paid, today)
            if installment.status != status:
                installment.status = status
                installment.save(update_fields=['status'])

    # ------------------------------------------------------------- fee summary
    @staticmethod
    def student_fee_summary(student_user: User) -> dict[str, Any]:
        """Computed fee summary for one student. Read-only; nothing is persisted.

        ``total_paid`` (Fees Paid) = Σ payments − Σ approved refunds.
        ``pending_balance`` = max(billed − total_paid, 0) with a zero floor.
        ``billed`` = scheduled installment total when a schedule exists, else
        ``agreed_fee``. No discount/concession/scholarship adjustments; no
        ``net_fee``. See module docstring for the full contract.
        """
        profile = getattr(student_user, 'student_profile', None)

        agreed_fee = _money(getattr(profile, 'agreed_fee', 0) if profile is not None else 0)

        recon = FinanceService.student_reconciliation(student_user)
        total_paid = recon['total_paid']
        scheduled_total = recon['scheduled_total']
        billed_total = recon['billed_total']
        pending_balance = recon['pending_balance']
        next_due_date = recon['next_due_date']
        open_installments = recon['open_installments']

        today = timezone.now().date()
        overdue = any(i.due_date < today for i in open_installments) and pending_balance > ZERO

        if pending_balance <= ZERO:
            fee_status = FEE_STATUS_PAID
        elif overdue:
            fee_status = FEE_STATUS_OVERDUE
        elif total_paid > ZERO:
            fee_status = FEE_STATUS_PARTIALLY_PAID
        else:
            fee_status = FEE_STATUS_PENDING

        def money(value: Decimal) -> str:
            return str(value.quantize(CENT))

        total_paid_q = total_paid.quantize(CENT)
        return {
            'currency': 'INR',
            'agreed_fee': money(agreed_fee),
            'billed_total': money(billed_total),
            'scheduled_total': money(scheduled_total),
            'total_paid': money(total_paid_q),
            'fees_paid': money(total_paid_q),  # alias of total_paid
            'pending_balance': money(pending_balance),
            'outstanding_balance': money(pending_balance),  # DEPRECATED alias
            'fee_notes': getattr(profile, 'fee_notes', None) or None,
            'next_due_date': next_due_date.isoformat() if next_due_date else None,
            'next_due': next_due_date.isoformat() if next_due_date else None,  # alias
            'fee_status': fee_status,
        }

    # ------------------------------------------------------------- payments
    @staticmethod
    @transaction.atomic
    def record_payment(
        student_user: User,
        amount: float | Decimal | str,
        payment_mode: str,
        reference_number: str | None = None,
        installment_id: str | None = None,
        recorded_by: User | None = None,
        actor: User | None = None,
    ) -> tuple[Payment, Receipt]:
        """Record a payment + linked receipt atomically. Supports partial payments.

        Re-computes the linked installment's status (PAID only when covered;
        PARTIALLY_PAID otherwise) and reconciles the student. Role + branch
        permissions are enforced when ``actor``/``recorded_by`` is a request
        user. ``select_for_update`` locks the installment + student rows so
        concurrent edits or collections cannot corrupt balances. A receipt row
        never counts money twice.
        """
        acting = actor or recorded_by
        if acting is not None:
            FinanceService.assert_finance_writer(acting)
            FinanceService.assert_student_in_scope(acting, student_user)

        amount = _money(amount)
        if amount <= ZERO:
            raise ValidationError({'amount': ['Enter a payment amount greater than zero.']})
        if payment_mode not in {c for c, _ in Payment.MODE_CHOICES}:
            raise ValidationError({'payment_mode': ['Choose a valid payment mode.']})

        # Lock the student row so concurrent collections serialise.
        student_user = User.objects.select_for_update().get(pk=student_user.pk)

        installment = None
        if installment_id:
            installment = (
                Installment.objects.select_for_update()
                .filter(id=installment_id, is_deleted=False)
                .first()
            )
            if installment is None:
                raise ValidationError({'installment_id': ['Unknown or inactive installment.']})
            if installment.student_id != student_user.pk:
                raise ValidationError({'installment_id': ['Installment does not belong to this student.']})

        payment = Payment.objects.create(
            student=student_user,
            installment=installment,
            amount=amount,
            payment_mode=payment_mode,
            reference_number=reference_number or f"REF-{uuid.uuid4().hex[:8].upper()}",
            recorded_by=recorded_by or acting,
        )

        # Generate linked receipt; receipt itself does not mutate balances.
        receipt_num = f"REC-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
        receipt = Receipt.objects.create(
            receipt_number=receipt_num,
            payment=payment,
            pdf_url=f"https://institute-crm-storage-bucket.s3.amazonaws.com/receipts/{receipt_num}.pdf",
        )

        if installment:
            FinanceService.reconcile_installment(installment)
        FinanceService.reconcile_student(student_user)

        # Audit trail (never breaks the payment itself).
        from institute_crm import audit
        audit.record_audit(
            actor=acting, action=audit.PAYMENT, instance=payment, model_name='Payment',
            changes={
                'amount': str(amount.quantize(CENT)), 'payment_mode': payment_mode,
                'installment': str(installment.pk) if installment else None,
                'student': str(student_user.pk), 'receipt': receipt_num,
            },
        )

        # Notify (best-effort; a notification outage must not roll back money).
        try:
            msg = f"Payment of INR {amount} received via {payment_mode}. Receipt No: {receipt_num}."
            notification_service.send_email(
                recipient_email=student_user.email,
                subject=f"Fee Payment Receipt #{receipt_num}",
                body_html=f"<h3>Payment Receipt</h3><p>{msg}</p>",
            )
        except Exception:  # pragma: no cover - notification outage
            logger.warning("Payment notification failed", exc_info=True)

        logger.info(f"Payment recorded: {payment.id} for student {student_user.id}")
        return payment, receipt

    @staticmethod
    @transaction.atomic
    def edit_payment_amount(
        actor: User,
        payment: Payment,
        amount: float | Decimal | str,
    ) -> Payment:
        """Edit a previously recorded payment amount. Role + branch enforced.

        Validates the new amount, records who changed it and when (fields +
        audit trail), keeps the receipt linked, and reconciles the installment +
        fee summary. ``select_for_update`` locks the payment + installment +
        student rows; balances cannot be corrupted by concurrent edits.
        """
        from institute_crm import audit
        from institute_crm.exceptions import NotFoundError

        FinanceService.assert_finance_writer(actor)
        FinanceService.assert_student_in_scope(actor, payment.student)

        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.is_deleted:
            raise NotFoundError('Payment not found.')

        new_amount = _money(amount)
        if new_amount <= ZERO:
            raise ValidationError({'amount': ['Enter a payment amount greater than zero.']})

        previous_amount = payment.amount
        if _money(previous_amount) == new_amount:
            return payment  # no-op

        # Lock dependent rows for a consistent recompute.
        student = User.objects.select_for_update().get(pk=payment.student_id)
        installment = None
        if payment.installment_id:
            installment = (
                Installment.objects.select_for_update()
                .filter(pk=payment.installment_id)
                .first()
            )

        payment.amount = new_amount
        payment.amount_updated_by = actor
        payment.amount_updated_at = timezone.now()
        payment.save(update_fields=['amount', 'amount_updated_by', 'amount_updated_at'])

        if installment:
            FinanceService.reconcile_installment(installment)
        FinanceService.reconcile_student(student)

        # Receipt stays linked and shows the corrected amount consistently.
        receipt = getattr(payment, 'receipt', None)

        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=payment, model_name='Payment',
            changes={
                'amount': {'from': str(_money(previous_amount)), 'to': str(new_amount)},
                'amount_updated_by': str(actor.pk),
                'amount_updated_at': payment.amount_updated_at.isoformat(),
                'receipt_kept': receipt.receipt_number if receipt else None,
            },
        )
        return payment

    @staticmethod
    @transaction.atomic
    def delete_payment(actor: User, payment: Payment) -> None:
        """Soft-delete a payment (mistaken entry); reconcile; audited."""
        from institute_crm import audit

        FinanceService.assert_finance_writer(actor)
        FinanceService.assert_student_in_scope(actor, payment.student)

        student = User.objects.select_for_update().get(pk=payment.student_id)
        installment = None
        if payment.installment_id:
            installment = Installment.objects.select_for_update().filter(pk=payment.installment_id).first()

        payment.soft_delete()
        if installment:
            FinanceService.reconcile_installment(installment)
        FinanceService.reconcile_student(student)

        audit.record_audit(
            actor=actor, action=audit.DELETE, instance=payment, model_name='Payment',
            changes={'soft_delete': True, 'amount': str(payment.amount)},
        )

    # ----------------------------------------------------- installment plans
    @staticmethod
    def validate_installment_schedule(
        *,
        agreed_fee,
        installments: list[dict],
        num_installments: int | None = None,
    ) -> list[dict]:
        """Validate a customized dated installment schedule. Returns normalized rows.

        Rules: count >= 1 (and == ``num_installments`` when given); count matches
        number of rows; every amount is non-negative (monetary, 2dp); due dates
        are valid ISO dates in non-decreasing order; scheduled amounts reconcile
        *exactly* to the agreed/billed fee (``agreed_fee``, including any
        explicitly supported deposit, which is simply a scheduled installment).
        """
        from institute_crm.exceptions import ValidationFailed

        total = _money(agreed_fee)
        if total < ZERO:
            raise ValidationFailed('Agreed fee must be non-negative.', field_errors={'agreed_fee': ['Enter zero or more.']})

        if not isinstance(installments, list) or len(installments) < 1:
            raise ValidationFailed(
                'At least one installment is required.',
                field_errors={'installments': ['Choose at least one installment.']},
            )
        count = len(installments)
        if num_installments is not None:
            try:
                requested = int(num_installments)
            except (TypeError, ValueError):
                raise ValidationFailed(
                    'num_installments must be an integer.',
                    field_errors={'num_installments': ['Enter a whole number of installments.']},
                )
            if requested != count:
                raise ValidationFailed(
                    f'num_installments ({requested}) does not match the number of installment rows ({count}).',
                    field_errors={'num_installments': ['Must match the number of installments.']},
                )
            if requested < 1:
                raise ValidationFailed('num_installments must be at least 1.', field_errors={'num_installments': ['Enter 1 or more.']})

        normalized = []
        scheduled = ZERO
        previous_date = None
        from datetime import date as _date

        for idx, row in enumerate(installments, start=1):
            if not isinstance(row, dict):
                raise ValidationFailed(f'Installment {idx} is invalid.', field_errors={'installments': [f'Row {idx} invalid.']})
            # amount
            raw_amount = row.get('amount')
            try:
                amount_d = Decimal(str(raw_amount))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationFailed(
                    f'Installment {idx} amount is invalid.',
                    field_errors={'installments': [f'Row {idx}: enter a valid amount.']},
                )
            # valid currency precision: at most two decimal places (no silent rounding)
            if not amount_d.is_finite() or _decimal_places(amount_d) > 2:
                raise ValidationFailed(
                    f'Installment {idx} amount has more than two decimal places.',
                    field_errors={'installments': [f'Row {idx}: amount must have at most 2 decimal places.']},
                    code='invalid_precision',
                )
            try:
                amount = amount_d.quantize(CENT)
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationFailed(
                    f'Installment {idx} amount is invalid.',
                    field_errors={'installments': [f'Row {idx}: enter a valid amount.']},
                )
            if amount < ZERO:
                raise ValidationFailed(
                    f'Installment {idx} amount must be non-negative.',
                    field_errors={'installments': [f'Row {idx}: amount cannot be negative.']},
                )
            # due date
            raw_date = row.get('due_date')
            try:
                if isinstance(raw_date, _date):
                    due = raw_date
                else:
                    due = _date.fromisoformat(str(raw_date).strip())
            except (ValueError, TypeError, AttributeError):
                raise ValidationFailed(
                    f'Installment {idx} due date is invalid.',
                    field_errors={'installments': [f'Row {idx}: enter a valid date (YYYY-MM-DD).']},
                )
            if previous_date is not None and due < previous_date:
                raise ValidationFailed(
                    'Installment due dates must be in chronological order.',
                    field_errors={'installments': ['Due dates must not go backwards.']},
                )
            previous_date = due
            scheduled += amount
            norm = {'amount': amount, 'due_date': due.isoformat(), 'installment_number': idx}
            if row.get('id'):
                norm['id'] = str(row['id'])
            normalized.append(norm)

        if scheduled.quantize(CENT) != total.quantize(CENT):
            raise ValidationFailed(
                f'Scheduled installment amounts ({scheduled.quantize(CENT)}) must reconcile exactly to the agreed fee ({total.quantize(CENT)}).',
                field_errors={'installments': [f'Amounts total {scheduled.quantize(CENT)}; must equal {total.quantize(CENT)}.']},
                code='schedule_total_mismatch',
            )

        return normalized

    @staticmethod
    @transaction.atomic
    def create_fee_plan(
        *,
        actor: User | None,
        student_user: User,
        agreed_fee,
        installments: list[dict],
        num_installments: int | None = None,
        notes: str | None = None,
        source: str = StudentFeePlan.SOURCE_ADMISSION,
        replace_existing: bool = False,
        fee_structure: 'FeeStructure | None' = None,
        check_permissions: bool = True,
    ) -> StudentFeePlan:
        """Create a per-student fee plan + dated installments atomically.

        If ``replace_existing`` is set, any existing *unpaid* schedule for the
        student is superseded (soft-deleted) first; payments, refunds, receipts
        and paid history are never touched. Scheduled amounts reconcile exactly
        to ``agreed_fee``. Role + branch permissions enforced when ``actor`` is
        a request user.
        """
        if actor is not None and check_permissions:
            FinanceService.assert_finance_writer(actor)
            FinanceService.assert_student_in_scope(actor, student_user)

        normalized = FinanceService.validate_installment_schedule(
            agreed_fee=agreed_fee, installments=installments, num_installments=num_installments,
        )

        student_user = User.objects.select_for_update().get(pk=student_user.pk)

        if replace_existing:
            # supersede only the not-yet-paid schedule; keep history + payments.
            existing = Installment.objects.select_for_update().filter(student=student_user, is_deleted=False)
            for inst in existing:
                paid = FinanceService.installment_paid_amount(inst)
                if paid <= ZERO:
                    inst.soft_delete()
            StudentFeePlan.objects.select_for_update().filter(student=student_user, is_deleted=False).update(is_deleted=True)

        plan = StudentFeePlan.objects.create(
            student=student_user,
            total_amount=_money(agreed_fee),
            num_installments=len(normalized),
            created_by=actor,
            source=source,
            notes=notes,
            fee_structure=fee_structure,
        )

        for row in normalized:
            Installment.objects.create(
                student=student_user,
                fee_plan=plan,
                fee_structure=fee_structure,
                installment_number=row['installment_number'],
                due_date=row['due_date'],
                amount=row['amount'],
                status=Installment.STATUS_PENDING,
            )

        FinanceService.reconcile_student(student_user)

        from institute_crm import audit
        audit.record_audit(
            actor=actor, action=audit.CREATE, instance=plan, model_name='StudentFeePlan',
            changes={
                'total_amount': str(_money(agreed_fee)),
                'num_installments': len(normalized),
                'installments': [
                    {'installment_number': r['installment_number'], 'due_date': r['due_date'], 'amount': str(r['amount'])}
                    for r in normalized
                ],
            },
        )
        return plan

    # ---------------------------------------------- schedule edit permission
    #: Roles that are never allowed to edit an installment schedule. Every other
    #: internal-staff role can, subject to student visibility + branch scope.
    SCHEDULE_EDITOR_EXCLUDED_ROLES = (Role.STUDENT, Role.PARENT)

    @staticmethod
    def assert_schedule_editor(actor: User | None, student_user: User) -> None:
        """Authorize installment-schedule view/edit for one student.

        Every internal-staff role that can access the student profile may edit the
        schedule, subject to the SAME student-visibility and branch restrictions
        already enforced for the profile. Students and parents are read-only.
        Enforced on the API, not just hidden buttons. Payment / refund / receipt
        write permissions are separate and NOT granted here.
        """
        from institute_crm.exceptions import NotFoundError, PermissionDeniedError

        from institute_crm.scoping import is_global

        if not (actor and getattr(actor, 'is_authenticated', False)):
            raise PermissionDeniedError('Authentication is required.', code='not_authenticated')
        role_code = actor.role_code
        if not is_global(actor) and (
            role_code in FinanceService.SCHEDULE_EDITOR_EXCLUDED_ROLES or role_code is None
        ):
            raise PermissionDeniedError(
                'Only internal staff can edit installment schedules.',
                code='role_not_permitted',
            )
        # branch isolation
        FinanceService.assert_student_in_scope(actor, student_user)
        # student visibility (same scoping as the student profile API)
        from users_profiles.services.profile_service import ProfileService

        if not ProfileService.filter_students(actor).filter(user_id=student_user.pk).exists():
            raise NotFoundError('Student not found.')

    # ------------------------------------------------- schedule update (atomic)
    @staticmethod
    @transaction.atomic
    def update_fee_plan(
        *,
        actor: User | None,
        student_user: User,
        installments: list[dict],
        num_installments: int | None = None,
        notes: str | None = None,
    ) -> StudentFeePlan:
        """Atomically replace a student's installment schedule.

        Supports students with no per-student plan yet, students whose plan was
        created by another staff member (no ``created_by`` check), and students
        with a legacy course-level (``fee_structure``-linked, ``fee_plan=NULL``)
        schedule. Nothing is hard-deleted: unpaid rows removed by the edit are
        soft-deleted; payments, refunds, receipts and audit records are never
        touched. A paid / partially paid installment cannot be silently dropped
        and its amount cannot be reduced below what has already been paid on it.

        Validation (server-side, entire schedule): >=1 row; count matches
        ``num_installments``; valid chronological due dates; non-negative amounts;
        <=2dp currency precision; scheduled total reconciles EXACTLY to the
        student's agreed/billed fee. Row locks (``select_for_update``) make the
        change atomic. ``StudentFeePlan.total_amount``, installment statuses,
        pending balance and next due date are recomputed afterwards. Audited with
        actor + time.
        """
        from institute_crm import audit
        from institute_crm.exceptions import ValidationFailed

        FinanceService.assert_schedule_editor(actor, student_user)

        # Lock the student + profile rows for a consistent read + recompute.
        student_user = User.objects.select_for_update().get(pk=student_user.pk)
        profile = None
        try:
            from users_profiles.models import StudentProfile

            profile = (
                StudentProfile.objects.select_for_update()
                .filter(user_id=student_user.pk, is_deleted=False)
                .first()
            )
        except Exception:
            profile = None

        agreed_fee = _money(profile.agreed_fee) if profile is not None else ZERO
        if agreed_fee < ZERO:
            raise ValidationFailed('Agreed fee must be non-negative.', field_errors={'agreed_fee': ['Enter zero or more.']})

        # Lock every currently-live installment for this student (per-student AND
        # legacy course-level rows) before recomputing.
        existing = list(
            Installment.objects.select_for_update()
            .filter(student=student_user, is_deleted=False)
            .order_by('due_date', 'installment_number', 'pk')
        )

        # Pre-change reconciliation -> per-row paid amounts (linked + FIFO).
        pre = FinanceService.student_reconciliation(student_user)
        paid_now: dict = dict(pre['allocated'])
        linked_paid = {e.pk: FinanceService.installment_paid_amount(e) for e in existing}

        normalized = FinanceService.validate_installment_schedule(
            agreed_fee=agreed_fee, installments=installments, num_installments=num_installments,
        )

        # ---- match edited rows to existing installments (by id, else by order)
        existing_by_id = {str(e.pk): e for e in existing}
        matched_existing_ids: set = set()
        match_for_row: dict = {}
        for idx, row in enumerate(normalized):
            target = None
            rid = row.get('id')
            if rid:
                target = existing_by_id.get(str(rid))
                if target is None:
                    raise ValidationFailed(
                        f'Installment {row["installment_number"]} references an unknown installment id.',
                        field_errors={'installments': [f'Row {row["installment_number"]}: unknown installment id.']},
                        code='unknown_installment',
                    )
                if str(target.pk) in matched_existing_ids:
                    raise ValidationFailed(
                        'Each existing installment may appear at most once.',
                        field_errors={'installments': ['Duplicate installment id in schedule.']},
                        code='duplicate_installment',
                    )
            else:
                candidate = existing[idx] if idx < len(existing) else None
                if candidate is not None and str(candidate.pk) not in matched_existing_ids:
                    target = candidate
            if target is not None:
                matched_existing_ids.add(str(target.pk))
                match_for_row[idx] = target

        # ---- paid safeguards: never drop a paid row; never reduce below paid
        for e in existing:
            paid = paid_now.get(e.pk, ZERO) or ZERO
            if paid <= ZERO and (linked_paid.get(e.pk, ZERO) or ZERO) <= ZERO:
                continue
            key = str(e.pk)
            if key not in matched_existing_ids:
                raise ValidationFailed(
                    'A paid or partially paid installment cannot be dropped. '
                    'Keep its row (and id) in the schedule.',
                    field_errors={'installments': [f'Cannot remove paid installment #{e.installment_number}.']},
                    code='paid_installment_conflict',
                )
            # find the edited row that maps to this installment
            new_amount = None
            for idx, target in match_for_row.items():
                if target.pk == e.pk:
                    new_amount = normalized[idx]['amount']
                    break
            floor = max(paid, linked_paid.get(e.pk, ZERO) or ZERO)
            if new_amount is None or new_amount < floor:
                raise ValidationFailed(
                    f'Installment #{e.installment_number} has {floor.quantize(CENT)} already paid; '
                    'its amount cannot be reduced below the paid amount.',
                    field_errors={'installments': [f'Row keeps paid amount {floor.quantize(CENT)}.']},
                    code='paid_installment_conflict',
                )

        # ---- find or create the per-student plan (never duplicate; no created_by check)
        plan = (
            StudentFeePlan.objects.select_for_update()
            .filter(student=student_user, is_deleted=False)
            .order_by('created_at', 'pk')
            .first()
        )
        if plan is None:
            plan = StudentFeePlan.objects.create(
                student=student_user,
                total_amount=agreed_fee,
                num_installments=len(normalized),
                created_by=actor,
                source=StudentFeePlan.SOURCE_MANUAL,
                notes=notes,
            )
        plan = StudentFeePlan.objects.select_for_update().get(pk=plan.pk)

        before_snapshot = [
            {'id': str(e.pk), 'installment_number': e.installment_number,
             'due_date': e.due_date.isoformat(), 'amount': str(_money(e.amount)),
             'fee_plan': str(e.fee_plan_id) if e.fee_plan_id else None,
             'fee_structure': str(e.fee_structure_id) if e.fee_structure_id else None}
            for e in existing
        ]

        plan.total_amount = agreed_fee
        plan.num_installments = len(normalized)
        if notes is not None:
            plan.notes = notes
        plan.save()

        kept_ids: set = set()
        for idx, row in enumerate(normalized, start=1):
            target = match_for_row.get(idx - 1)
            if target is not None:
                target.amount = row['amount']
                target.due_date = row['due_date']
                target.installment_number = idx
                if target.fee_plan_id != plan.pk:
                    target.fee_plan = plan  # adopt legacy course-level row; keep fee_structure
                target.save()
                kept_ids.add(target.pk)
            else:
                created = Installment.objects.create(
                    student=student_user,
                    fee_plan=plan,
                    fee_structure=None,
                    installment_number=idx,
                    due_date=row['due_date'],
                    amount=row['amount'],
                    status=Installment.STATUS_PENDING,
                )
                kept_ids.add(created.pk)

        # Soft-delete removed rows (only unpaid ones reach here); never hard-delete.
        for e in existing:
            if e.pk in kept_ids:
                continue
            e.soft_delete()

        # Collapse any duplicate active plans onto the single per-student plan.
        for other in (
            StudentFeePlan.objects.select_for_update()
            .filter(student=student_user, is_deleted=False)
            .exclude(pk=plan.pk)
        ):
            other.soft_delete()

        FinanceService.reconcile_student(student_user)

        after_snapshot = [
            {'id': str(i.pk), 'installment_number': i.installment_number,
             'due_date': i.due_date.isoformat(), 'amount': str(_money(i.amount)),
             'status': i.status, 'fee_plan': str(i.fee_plan_id) if i.fee_plan_id else None}
            for i in FinanceService._live_installments(student_user)
        ]
        summary = FinanceService.student_fee_summary(student_user)
        audit.record_audit(
            actor=actor,
            action=audit.FEE_PLAN,
            instance=plan,
            model_name='StudentFeePlan',
            changes={
                'student': str(student_user.pk),
                'total_amount': str(_money(agreed_fee)),
                'num_installments': len(normalized),
                'before': before_snapshot,
                'after': after_snapshot,
                'pending_balance': summary['pending_balance'],
                'next_due_date': summary['next_due_date'],
            },
        )
        return plan

    @staticmethod
    def split_total(total, n: int) -> list[Decimal]:
        """Split ``total`` into ``n`` non-negative Decimal parts summing exactly."""
        total = _money(total)
        n = int(n)
        if n < 1:
            return []
        base = (total / n).quantize(CENT, rounding='ROUND_DOWN')
        parts = [base] * n
        remainder = total - base * n
        i = 0
        while remainder > ZERO and i < n:
            parts[i] += CENT
            remainder -= CENT
            i += 1
        return parts

    # ------------------------------------------------------------- refunds
    @staticmethod
    @transaction.atomic
    def process_refund(
        actor: User,
        student_user: User,
        amount: float,
        reason: str,
        installment_id: str | None = None,
    ) -> Refund:
        from institute_crm import audit

        FinanceService.assert_finance_writer(actor)
        FinanceService.assert_student_in_scope(actor, student_user)
        amount_d = _money(amount)
        if amount_d <= ZERO:
            raise ValidationError({'amount': ['Enter a refund amount greater than zero.']})
        installment = None
        if installment_id:
            installment = Installment.objects.select_for_update().filter(pk=installment_id, is_deleted=False).first()
        refund = Refund.objects.create(
            student=student_user,
            amount=amount_d,
            reason=reason,
            status='REQUESTED',
            installment=installment,
        )
        logger.info(f"Refund request created: {refund.id} by user {actor.id}")
        audit.record_audit(
            actor=actor, action=audit.REFUND, instance=refund, model_name='Refund',
            changes={'amount': str(amount_d), 'status': 'REQUESTED'},
        )
        return refund

    @staticmethod
    @transaction.atomic
    def set_refund_status(actor: User, refund: Refund, status: str) -> Refund:
        """Approve/reject a refund; reconcile totals; audited."""
        from institute_crm import audit

        FinanceService.assert_finance_writer(actor)
        FinanceService.assert_student_in_scope(actor, refund.student)
        target = (status or '').strip().upper()
        if target not in {c for c, _ in Refund.STATUS_CHOICES}:
            raise ValidationError({'status': ['Choose REQUESTED, APPROVED or REJECTED.']})
        previous = refund.status
        refund.status = target
        if target == 'APPROVED':
            refund.processed_by = actor
        refund.save(update_fields=['status', 'processed_by'])

        student = User.objects.select_for_update().get(pk=refund.student_id)
        installment = None
        if refund.installment_id:
            installment = Installment.objects.select_for_update().filter(pk=refund.installment_id).first()
        if installment:
            FinanceService.reconcile_installment(installment)
        FinanceService.reconcile_student(student)

        audit.record_audit(
            actor=actor, action=audit.REFUND, instance=refund, model_name='Refund',
            changes={'status': {'from': previous, 'to': target}},
        )
        return refund
