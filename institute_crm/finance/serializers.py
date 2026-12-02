from decimal import Decimal

from rest_framework import serializers
from finance.models import (
    FeeStructure, FeeDiscount, Installment, Payment, Receipt, Refund, StudentFeePlan,
)

class FeeStructureSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True)

    class Meta:
        model = FeeStructure
        fields = ['id', 'course', 'course_title', 'total_amount', 'deposit_amount', 'num_installments']


class FeeDiscountSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeDiscount
        fields = ['id', 'title', 'discount_percentage', 'fixed_discount']


class InstallmentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.get_full_name', read_only=True)
    paid_amount = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = Installment
        fields = [
            'id', 'student', 'student_name', 'fee_structure', 'fee_plan',
            'installment_number', 'due_date', 'amount', 'status',
            'paid_amount', 'remaining_amount', 'overdue',
        ]
        read_only_fields = ['paid_amount', 'remaining_amount', 'overdue', 'status']

    def _recon(self, obj):
        # Cache per student on this serializer instance (many=True shares it),
        # so a schedule list does not run reconciliation per row.
        cache = getattr(self, '_recon_cache', None)
        if cache is None:
            cache = {}
            self._recon_cache = cache
        key = obj.student_id
        if key not in cache:
            from finance.services.finance_service import FinanceService

            cache[key] = FinanceService.student_reconciliation(obj.student)
        return cache[key]

    def _paid(self, obj) -> str:
        recon = self._recon(obj)
        return str(recon['allocated'].get(obj.pk, Decimal('0')).quantize(Decimal('0.01')))

    def get_paid_amount(self, obj) -> str:
        return self._paid(obj)

    def get_remaining_amount(self, obj) -> str:
        recon = self._recon(obj)
        remaining = recon['remaining'].get(obj.pk, Decimal('0'))
        return str(max(remaining, Decimal('0')).quantize(Decimal('0.01')))

    def get_overdue(self, obj) -> bool:
        from django.utils import timezone

        remaining = Decimal(self.get_remaining_amount(obj))
        return bool(remaining > 0 and obj.due_date and obj.due_date < timezone.now().date())


class ReceiptSerializer(serializers.ModelSerializer):
    # Amount evidenced by the linked payment; receipt itself stores no money.
    amount = serializers.DecimalField(source='payment.amount', max_digits=10, decimal_places=2, read_only=True)
    payment_mode = serializers.CharField(source='payment.payment_mode', read_only=True)
    student = serializers.UUIDField(source='payment.student_id', read_only=True)

    class Meta:
        model = Receipt
        fields = ['id', 'receipt_number', 'payment', 'issue_date', 'pdf_url', 'amount', 'payment_mode', 'student']


class PaymentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.get_full_name', read_only=True)
    receipt = ReceiptSerializer(read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id', 'student', 'student_name', 'installment', 'amount', 'payment_mode',
            'reference_number', 'payment_date', 'recorded_by',
            'amount_updated_by', 'amount_updated_at', 'receipt',
        ]
        read_only_fields = ['payment_date', 'recorded_by', 'amount_updated_by', 'amount_updated_at', 'receipt']


class RefundSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.get_full_name', read_only=True)

    class Meta:
        model = Refund
        fields = ['id', 'student', 'student_name', 'amount', 'reason', 'status', 'processed_by', 'installment', 'created_at']


class RecordPaymentSerializer(serializers.Serializer):
    student_id = serializers.UUIDField()
    installment_id = serializers.UUIDField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    payment_mode = serializers.CharField()
    reference_number = serializers.CharField(required=False, allow_blank=True)


class EditPaymentAmountSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))


class InstallmentInputSerializer(serializers.Serializer):
    due_date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    installment_number = serializers.IntegerField(required=False, min_value=1)


INSTALLMENT_DURATIONS = ['MONTHLY', 'ONE_AND_HALF_MONTHS', 'TWO_MONTHS', 'THREE_MONTHS']
PAYMENT_MODES = ['CASH', 'UPI', 'CARD', 'BANK_TRANSFER']


class CreateFeePlanSerializer(serializers.Serializer):
    student_id = serializers.UUIDField()
    agreed_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    total_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    num_installments = serializers.IntegerField(required=False, min_value=1)
    # Explicit dated rows (backwards compatibility); when omitted a duration-driven
    # schedule is generated automatically.
    installments = InstallmentInputSerializer(many=True, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    replace_existing = serializers.BooleanField(required=False, default=False)
    # Duration-driven scheduling + down payment.
    installment_duration = serializers.ChoiceField(choices=INSTALLMENT_DURATIONS, required=False, allow_null=True)
    down_payment = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, default=0)
    down_payment_mode = serializers.ChoiceField(choices=PAYMENT_MODES, required=False, default='CASH')
    down_payment_reference = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    first_payment_date = serializers.DateField(required=False, allow_null=True)
    duration_months = serializers.IntegerField(required=False, min_value=1)


class UpdateInstallmentInputSerializer(serializers.Serializer):
    """One edited schedule row for :class:`UpdateFeePlanSerializer`.

    `id` optionally identifies an existing installment to revise in place (its
    payment/refund history is preserved). Server re-validates everything; only
    due_date + amount are editable, installment_number is recomputed.
    """
    id = serializers.UUIDField(required=False, allow_null=True)
    due_date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    installment_number = serializers.IntegerField(required=False, min_value=1)


class UpdateFeePlanSerializer(serializers.Serializer):
    """Coherent whole-schedule update for one already-registered student."""
    student_id = serializers.UUIDField()
    num_installments = serializers.IntegerField(required=False, min_value=1)
    # Explicit rows; when omitted a duration-driven schedule is regenerated.
    installments = UpdateInstallmentInputSerializer(many=True, required=False)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    installment_duration = serializers.ChoiceField(choices=INSTALLMENT_DURATIONS, required=False, allow_null=True)
    down_payment = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True)
    down_payment_mode = serializers.ChoiceField(choices=PAYMENT_MODES, required=False, allow_null=True)
    down_payment_reference = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    first_payment_date = serializers.DateField(required=False, allow_null=True)


class StudentFeePlanSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.get_full_name', read_only=True)
    installments = InstallmentSerializer(many=True, read_only=True)

    class Meta:
        model = StudentFeePlan
        fields = [
            'id', 'student', 'student_name', 'total_amount', 'num_installments',
            'fee_structure', 'created_by', 'source', 'notes', 'installments', 'created_at',
            'installment_duration', 'down_payment',
        ]
