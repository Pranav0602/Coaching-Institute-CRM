"""
HTTP controller layer for the finance app.
Views validate requests and delegate execution to FinanceService.

Permissions: reads are branch-scoped; **writes are restricted to receptionist /
admin roles** (`FINANCE_WRITE_ROLES`: RECEPTIONIST, BRANCH_ADMIN, SUPER_ADMIN,
ACCOUNTANT) and re-checked against the student's branch. Unauthorized roles and
cross-branch requests cannot create/edit installment plans, record/edit
payments, manage refunds, or alter fee structures.
"""
from __future__ import annotations

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from finance.models import FeeStructure, FeeDiscount, Installment, Payment, Receipt, Refund, StudentFeePlan
from finance.serializers import (
    FeeStructureSerializer, FeeDiscountSerializer, InstallmentSerializer,
    PaymentSerializer, ReceiptSerializer, RefundSerializer, RecordPaymentSerializer,
    EditPaymentAmountSerializer, CreateFeePlanSerializer, StudentFeePlanSerializer,
    UpdateFeePlanSerializer,
)
from finance.services.finance_service import FinanceService
from accounts.models import User
from accounts.services.user_service import UserService
from institute_crm.exceptions import ValidationFailed
from institute_crm.scoping import is_global


def _student_for_actor(actor, student_id) -> User:
    """Resolve a student for a finance write; unknown -> 404, cross-branch -> 403."""
    from institute_crm.exceptions import NotFoundError

    student = User.objects.filter(pk=student_id, is_deleted=False).first()
    if student is None:
        raise NotFoundError('User not found.')
    FinanceService.assert_student_in_scope(actor, student)
    return student


class FeeStructureViewSet(viewsets.ModelViewSet):
    queryset = FeeStructure.objects.filter(is_deleted=False).select_related('course')
    serializer_class = FeeStructureSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        FinanceService.assert_finance_writer(self.request.user)
        serializer.save()

    def perform_update(self, serializer):
        FinanceService.assert_finance_writer(self.request.user)
        serializer.save()

    def perform_destroy(self, instance):
        FinanceService.assert_finance_writer(self.request.user)
        instance.soft_delete()


class FeeDiscountViewSet(viewsets.ModelViewSet):
    queryset = FeeDiscount.objects.filter(is_deleted=False)
    serializer_class = FeeDiscountSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        FinanceService.assert_finance_writer(self.request.user)
        serializer.save()

    def perform_update(self, serializer):
        FinanceService.assert_finance_writer(self.request.user)
        serializer.save()

    def perform_destroy(self, instance):
        FinanceService.assert_finance_writer(self.request.user)
        instance.soft_delete()


class InstallmentViewSet(viewsets.ModelViewSet):
    serializer_class = InstallmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return FinanceService.filter_installments(
            self.request.user,
            student_id=self.request.query_params.get('student_id'),
            status=self.request.query_params.get('status'),
            branch_id=self.request.query_params.get('branch_id'),
        )

    # ---- writes: hardened. Prefer the atomic fee-plan endpoints. -----------
    def _check_write(self, request, student_user=None):
        FinanceService.assert_finance_writer(request.user)
        if student_user is not None:
            FinanceService.assert_student_in_scope(request.user, student_user)

    def perform_create(self, serializer):
        student_user = serializer.validated_data.get('student')
        self._check_write(self.request, student_user)
        # scheduled amounts are reconciled at plan level; single rows still validated
        instance = serializer.save(status=Installment.STATUS_PENDING)
        FinanceService.reconcile_student(instance.student)
        from institute_crm import audit
        audit.record_audit(
            actor=self.request.user, action=audit.CREATE, instance=instance, model_name='Installment',
            changes={'amount': str(instance.amount), 'due_date': instance.due_date.isoformat()},
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        self._check_write(self.request, instance.student)
        serializer.save()
        FinanceService.reconcile_student(instance.student)
        from institute_crm import audit
        audit.record_audit(
            actor=self.request.user, action=audit.UPDATE, instance=instance, model_name='Installment',
            changes={'amount': str(instance.amount), 'due_date': instance.due_date.isoformat()},
        )

    def perform_destroy(self, instance):
        self._check_write(self.request, instance.student)
        student = instance.student
        instance.soft_delete()
        FinanceService.reconcile_student(student)
        from institute_crm import audit
        audit.record_audit(
            actor=self.request.user, action=audit.DELETE, instance=instance, model_name='Installment',
            changes={'soft_delete': True},
        )

    @action(detail=False, methods=['get'], url_path='student-summary')
    def student_summary(self, request):
        """Computed fee summary for one student. Nothing stored; always live."""
        student_id = request.query_params.get('student_id')
        if not student_id:
            raise ValidationFailed(
                'A student_id is required.',
                field_errors={'student_id': ['This query parameter is required.']},
            )
        student = UserService.get_user_for_actor(request.user, student_id)
        return Response(FinanceService.student_fee_summary(student))


class StudentFeePlanViewSet(viewsets.ReadOnlyModelViewSet):
    """Per-student customized installment plans. Creation is atomic; writes hardened."""
    serializer_class = StudentFeePlanSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = StudentFeePlan.objects.filter(is_deleted=False).select_related('student', 'created_by').prefetch_related('installments')
        student_id = self.request.query_params.get('student_id')
        if student_id:
            qs = qs.filter(student_id=student_id)
        # branch scope
        from institute_crm.scoping import scope_to_branch
        qs = scope_to_branch(qs, self.request.user, branch_path='student__branch')
        return qs.order_by('-created_at')

    @action(detail=False, methods=['post'], url_path='create-plan')
    def create_plan(self, request):
        # role first, then branch scope
        FinanceService.assert_finance_writer(request.user)
        serializer = CreateFeePlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        student_user = _student_for_actor(request.user, data['student_id'])
        agreed_fee = data.get('agreed_fee')
        if agreed_fee is None:
            agreed_fee = data.get('total_amount')
        if agreed_fee is None:
            raise ValidationFailed(
                'agreed_fee (billed total) is required.',
                field_errors={'agreed_fee': ['Enter the agreed/billed fee.']},
            )

        plan = FinanceService.create_fee_plan(
            actor=request.user,
            student_user=student_user,
            agreed_fee=agreed_fee,
            installments=list(data['installments']) if data.get('installments') is not None else None,
            num_installments=data.get('num_installments'),
            notes=data.get('notes'),
            source=StudentFeePlan.SOURCE_MANUAL,
            replace_existing=data.get('replace_existing', False),
            installment_duration=data.get('installment_duration'),
            down_payment=data.get('down_payment') or 0,
            down_payment_mode=data.get('down_payment_mode') or 'CASH',
            down_payment_reference=data.get('down_payment_reference'),
            first_payment_date=data.get('first_payment_date'),
            duration_months=data.get('duration_months'),
        )
        return Response(StudentFeePlanSerializer(plan).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post', 'patch'], url_path='update-plan')
    def update_plan(self, request):
        """Atomically replace a registered student's installment schedule.

        Available to every internal-staff role that can access the student
        (subject to student visibility + branch scope); students/parents are
        read-only. NOT tied to who created the plan. Works for students with no
        per-student plan yet and legacy course-level schedules. Payment,
        refund, receipt and audit records are preserved; paid/partially-paid
        rows cannot be dropped or reduced below paid. Payment/refund/receipt
        WRITE permissions are separate and not granted here.
        """
        # shape validation first
        serializer = UpdateFeePlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        student_user = _student_for_actor(request.user, data['student_id'])
        FinanceService.assert_schedule_editor(request.user, student_user)

        plan = FinanceService.update_fee_plan(
            actor=request.user,
            student_user=student_user,
            installments=[
                {**row, 'id': str(row['id']) if row.get('id') else None}
                for row in data['installments']
            ] if data.get('installments') is not None else None,
            num_installments=data.get('num_installments'),
            notes=data.get('notes'),
            installment_duration=data.get('installment_duration'),
            down_payment=data.get('down_payment'),
            down_payment_mode=data.get('down_payment_mode'),
            down_payment_reference=data.get('down_payment_reference'),
            first_payment_date=data.get('first_payment_date'),
        )
        return Response(StudentFeePlanSerializer(plan).data, status=status.HTTP_200_OK)


class PaymentViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return FinanceService.filter_payments(
            self.request.user,
            student_id=self.request.query_params.get('student_id'),
            branch_id=self.request.query_params.get('branch_id'),
        )

    # Raw creation is disabled; use the `record-payment` action so a linked
    # receipt + reconciliation happen atomically.
    def create(self, request, *args, **kwargs):
        raise ValidationFailed(
            'Record payments via POST /finance/payments/record-payment/.',
            code='use_record_payment',
        )

    @action(detail=False, methods=['post'], url_path='record-payment')
    def record_payment(self, request):
        FinanceService.assert_finance_writer(request.user)
        serializer = RecordPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        student_user = _student_for_actor(request.user, serializer.validated_data['student_id'])
        payment, receipt = FinanceService.record_payment(
            student_user=student_user,
            amount=serializer.validated_data['amount'],
            payment_mode=serializer.validated_data['payment_mode'],
            reference_number=serializer.validated_data.get('reference_number') or None,
            installment_id=serializer.validated_data.get('installment_id'),
            recorded_by=request.user,
            actor=request.user,
        )
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)

    def _payment_for_write(self, request, pk) -> Payment:
        FinanceService.assert_finance_writer(request.user)
        try:
            payment = Payment.objects.select_related('student').get(pk=pk, is_deleted=False)
        except Payment.DoesNotExist:
            from institute_crm.exceptions import NotFoundError
            raise NotFoundError('Payment not found.')
        FinanceService.assert_student_in_scope(request.user, payment.student)
        return payment

    @action(detail=True, methods=['post', 'patch'], url_path='edit-amount')
    def edit_amount(self, request, pk=None):
        """Edit a previously recorded payment amount. Role + branch; audited."""
        payment = self._payment_for_write(request, pk)
        serializer = EditPaymentAmountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = FinanceService.edit_payment_amount(
            actor=request.user, payment=payment, amount=serializer.validated_data['amount'],
        )
        return Response(PaymentSerializer(updated).data)

    def update(self, request, *args, **kwargs):
        """PATCH/PUT edits a payment's amount only (everything else protected)."""
        payment = self._payment_for_write(request, kwargs.get('pk'))
        data = request.data if isinstance(request.data, dict) else {}
        if 'amount' not in data:
            raise ValidationFailed('Only `amount` may be edited on a payment.', field_errors={'amount': ['Required.']})
        serializer = EditPaymentAmountSerializer(data={'amount': data['amount']})
        serializer.is_valid(raise_exception=True)
        updated = FinanceService.edit_payment_amount(
            actor=request.user, payment=payment, amount=serializer.validated_data['amount'],
        )
        return Response(PaymentSerializer(updated).data)

    partial_update = update

    def destroy(self, request, *args, **kwargs):
        payment = self._payment_for_write(request, kwargs.get('pk'))
        FinanceService.delete_payment(actor=request.user, payment=payment)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReceiptViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Receipt.objects.filter(is_deleted=False).select_related('payment')
    serializer_class = ReceiptSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        from institute_crm.scoping import scope_to_branch
        qs = scope_to_branch(qs, self.request.user, branch_path='payment__student__branch')
        student_id = self.request.query_params.get('student_id')
        if student_id:
            qs = qs.filter(payment__student_id=student_id)
        # branch isolation for non-global callers without a branch
        if not is_global(self.request.user) and not getattr(self.request.user, 'branch_id', None):
            role = getattr(self.request.user, 'role_code', None)
            if role not in ('STUDENT', 'PARENT'):
                return qs.none()
        return qs


class RefundViewSet(viewsets.ModelViewSet):
    queryset = Refund.objects.filter(is_deleted=False).select_related('student')
    serializer_class = RefundSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        from institute_crm.scoping import scope_to_branch
        return scope_to_branch(qs, self.request.user, branch_path='student__branch')

    def create(self, request, *args, **kwargs):
        FinanceService.assert_finance_writer(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student_user = serializer.validated_data['student']
        FinanceService.assert_student_in_scope(request.user, student_user)
        refund = FinanceService.process_refund(
            actor=request.user,
            student_user=student_user,
            amount=serializer.validated_data['amount'],
            reason=serializer.validated_data.get('reason', ''),
            installment_id=str(serializer.validated_data['installment'].pk) if serializer.validated_data.get('installment') else None,
        )
        return Response(RefundSerializer(refund).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        FinanceService.assert_finance_writer(request.user)
        instance = self.get_object()
        FinanceService.assert_student_in_scope(request.user, instance.student)
        data = request.data if isinstance(request.data, dict) else {}
        # Only status transitions are editable on a refund.
        if 'status' in data:
            instance = FinanceService.set_refund_status(
                actor=request.user, refund=instance, status=data['status'],
            )
        return Response(RefundSerializer(instance).data)

    partial_update = update

    def destroy(self, request, *args, **kwargs):
        FinanceService.assert_finance_writer(request.user)
        instance = self.get_object()
        FinanceService.assert_student_in_scope(request.user, instance.student)
        student = instance.student
        instance.soft_delete()
        FinanceService.reconcile_student(student)
        return Response(status=status.HTTP_204_NO_CONTENT)
