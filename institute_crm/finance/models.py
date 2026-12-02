from django.db import models
from institute_crm.utils import BaseModel
from accounts.models import User
from academics.models import Course

class FeeStructure(BaseModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='fee_structures')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    deposit_amount = models.DecimalField(max_digits=10, decimal_places=2)
    num_installments = models.PositiveIntegerField(default=3)

    def __str__(self):
        return f"FeeStructure: {self.course.title} (Total: {self.total_amount})"


class FeeDiscount(BaseModel):
    title = models.CharField(max_length=150)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    fixed_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    def __str__(self):
        return f"Discount: {self.title}"


class StudentFeePlan(BaseModel):
    """Per-student, customized installment plan (the fee-plan model).

    Optional ``installment_duration`` records the duration interval used to
    auto-compute subsequent due dates (``MONTHLY``, ``ONE_AND_HALF_MONTHS``,
    ``TWO_MONTHS``, ``THREE_MONTHS``); nullable for legacy plans. ``down_payment``
    records any upfront payment; the matching ``Payment`` + ``Receipt`` are
    created atomically, and scheduled installments total ``total_amount -
    down_payment``.

    A plan pins the *billed* total for one student and the number of installments;
    the actual per-installment dates/amounts live on :class:`Installment` rows
    linked by ``Installment.fee_plan``. A per-student plan is created at admission
    (or migrated from legacy data) so a student is never forced through one global
    course-level :class:`FeeStructure`. The scheduled installment amounts must
    reconcile exactly to ``total_amount`` (including any explicitly supported
    deposit, which is simply a scheduled installment). ``total_amount`` is not a
    separately editable cached copy of what was paid; fees paid / pending balance
    remain derived from :class:`Payment` and :class:`Refund` records.
    """
    SOURCE_ADMISSION = 'ADMISSION'
    SOURCE_MANUAL = 'MANUAL'
    SOURCE_LEGACY_MIGRATION = 'LEGACY_MIGRATION'
    SOURCE_LEAD_CONVERSION = 'LEAD_CONVERSION'

    SOURCE_CHOICES = [
        (SOURCE_ADMISSION, 'Admission'),
        (SOURCE_MANUAL, 'Manual'),
        (SOURCE_LEGACY_MIGRATION, 'Legacy migration'),
        (SOURCE_LEAD_CONVERSION, 'Lead conversion'),
    ]

    #: Duration interval used to auto-compute subsequent installment due dates.
    DURATION_MONTHLY = 'MONTHLY'
    DURATION_ONE_AND_HALF_MONTHS = 'ONE_AND_HALF_MONTHS'
    DURATION_TWO_MONTHS = 'TWO_MONTHS'
    DURATION_THREE_MONTHS = 'THREE_MONTHS'

    INSTALLMENT_DURATION_CHOICES = [
        (DURATION_MONTHLY, 'Monthly'),
        (DURATION_ONE_AND_HALF_MONTHS, '1.5 Months'),
        (DURATION_TWO_MONTHS, '2 Months'),
        (DURATION_THREE_MONTHS, '3 Months'),
    ]

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='fee_plans')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    num_installments = models.PositiveIntegerField(default=1)
    #: Duration interval for auto due-date computation; nullable for legacy plans.
    installment_duration = models.CharField(
        max_length=30, choices=INSTALLMENT_DURATION_CHOICES, null=True, blank=True,
    )
    #: Upfront payment recorded atomically with the plan; scheduled installments
    #: total ``total_amount - down_payment``. Never double-counted in totals.
    down_payment = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fee_structure = models.ForeignKey(
        FeeStructure, on_delete=models.SET_NULL, null=True, blank=True, related_name='student_fee_plans',
    )
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    source = models.CharField(max_length=30, choices=SOURCE_CHOICES, default=SOURCE_ADMISSION)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"StudentFeePlan: {self.student.username} (Total: {self.total_amount}, {self.num_installments}x)"


class LegacyFeeAdjustment(BaseModel):
    """Finance-owned snapshot preserving legacy per-student fee adjustments.

    Created by migration *before* the obsolete ``StudentProfile`` fee-adjustment
    columns (``discount_amount`` / ``concession_amount`` / ``scholarship_amount``)
    are dropped. Nothing here is exposed on the student profile and nothing here
    is a live cached balance: it is an immutable audit record of what was
    previously applied, so historical fee adjustments are not silently discarded
    and the amount owed is provably unchanged. ``effective_billed_fee`` is
    ``max(original_agreed_fee - discount - concession - scholarship, 0)``;
    ``pending_balance_snapshot`` is the pending balance at migration time;
    ``agreed_fee`` on the profile was set to ``effective_billed_fee`` when no
    installment schedule overrides it, keeping the billed amount identical.
    """
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='legacy_fee_adjustments')
    reg_no = models.CharField(max_length=50, blank=True, default='')
    original_agreed_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    concession_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    scholarship_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    effective_billed_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    scheduled_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    billed_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_paid_snapshot = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pending_balance_snapshot = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    note = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"LegacyFeeAdjustment: {self.student.username} (billed {self.effective_billed_fee})"


class Installment(BaseModel):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PARTIALLY_PAID', 'Partially paid'),
        ('PAID', 'Paid'),
        ('OVERDUE', 'Overdue'),
    ]

    STATUS_PENDING = 'PENDING'
    STATUS_PARTIALLY_PAID = 'PARTIALLY_PAID'
    STATUS_PAID = 'PAID'
    STATUS_OVERDUE = 'OVERDUE'

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='installments')
    #: Legacy course-level structure. Nullable: a per-student ``fee_plan`` (or a
    #: standalone scheduled installment) no longer forces a global FeeStructure.
    fee_structure = models.ForeignKey(FeeStructure, on_delete=models.SET_NULL, null=True, blank=True)
    fee_plan = models.ForeignKey(StudentFeePlan, on_delete=models.CASCADE, null=True, blank=True, related_name='installments')
    installment_number = models.PositiveIntegerField()
    due_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', db_index=True)

    def __str__(self):
        return f"Installment #{self.installment_number} for {self.student.username} ({self.amount}) - {self.status}"


class Payment(BaseModel):
    MODE_CHOICES = [
        ('CASH', 'Cash'),
        ('CARD', 'Credit/Debit Card'),
        ('UPI', 'UPI'),
        ('BANK_TRANSFER', 'Bank Transfer'),
    ]

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payments')
    installment = models.ForeignKey(Installment, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='UPI')
    reference_number = models.CharField(max_length=100, unique=True, db_index=True)
    payment_date = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='recorded_payments')
    #: Who last changed the recorded amount, and when. Every amount change is also
    #: written to the ``AuditLog`` trail; these fields make it visible inline.
    amount_updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    amount_updated_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Payment: {self.reference_number} - {self.amount} ({self.student.username})"


class Receipt(BaseModel):
    receipt_number = models.CharField(max_length=100, unique=True, db_index=True)
    payment = models.OneToOneField(Payment, on_delete=models.CASCADE, related_name='receipt')
    issue_date = models.DateField(auto_now_add=True)
    pdf_url = models.URLField(max_length=500, blank=True, null=True)

    def __str__(self):
        return f"Receipt #{self.receipt_number}"


class Refund(BaseModel):
    STATUS_CHOICES = [
        ('REQUESTED', 'Requested'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='refunds')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='REQUESTED')
    processed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='processed_refunds')
    #: Optional installment this refund reverses. Approved refunds reduce fees
    #: paid; when an installment is named, its paid amount is recomputed too.
    installment = models.ForeignKey(Installment, on_delete=models.SET_NULL, null=True, blank=True, related_name='refunds')

    def __str__(self):
        return f"Refund request: {self.student.username} - {self.amount} ({self.status})"
