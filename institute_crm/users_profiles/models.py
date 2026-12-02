from django.db import models
import uuid
from institute_crm.utils import BaseModel
from accounts.models import User

class StudentProfile(BaseModel):
    # StudentProfile is identified by its registration number. The linked User
    # model keeps its UUID primary key for authentication and account relations.
    id = None

    GENDER_CHOICES = [
        ('MALE', 'Male'),
        ('FEMALE', 'Female'),
        ('OTHER', 'Other'),
    ]

    # ------------------------------------------------------ admission lifecycle
    #: PENDING - record created, admission not finalised.
    #: ACTIVE - admitted, not yet enrolled in a batch.
    #: ENROLLED - enrolled in at least one live course/batch.
    #: CANCELLED - admission cancelled; only cancelled-admission records with no
    #:   live enrolment may be removed from active views by the reception desk
    #:   (soft-deleted, history retained). Never hard-deleted.
    ADMISSION_PENDING = 'PENDING'
    ADMISSION_ACTIVE = 'ACTIVE'
    ADMISSION_ENROLLED = 'ENROLLED'
    ADMISSION_CANCELLED = 'CANCELLED'

    ADMISSION_STATUS_CHOICES = [
        (ADMISSION_PENDING, 'Pending'),
        (ADMISSION_ACTIVE, 'Active'),
        (ADMISSION_ENROLLED, 'Enrolled'),
        (ADMISSION_CANCELLED, 'Cancelled'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')
    #: Registration number (workbook heading "REG NO"). Renamed from `enrollment_number`;
    #: the old name is kept as a compatibility alias (see `enrollment_number` below).
    reg_no = models.CharField('REG NO', max_length=50, primary_key=True)
    dob = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default='MALE')
    blood_group = models.CharField(max_length=10, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    emergency_contact = models.CharField(max_length=20, blank=True, null=True)
    #: Second mobile number, stored as its own string - never a numeric field and
    #: never a comma-joined value inside `user.phone`. Blank when there is only one.
    secondary_phone = models.CharField(max_length=20, blank=True, null=True)
    #: Course the student enrolled in. Kept alongside the enrolment so reception can
    #: register a student before a batch is assigned; `CourseEnrolment` remains the
    #: authoritative record once a cohort exists.
    course = models.ForeignKey(
        'academics.Course', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='direct_students',
    )
    # Source roster labels retained when a spreadsheet does not provide enough
    # information to link the student to a catalog course or campus safely.
    academic_branch = models.CharField(max_length=20, blank=True, null=True)
    #: The student's college (free text). NOT linked to the CRM `Branch` model;
    #: blank when unknown. Optional for all existing and new records.
    college_name = models.CharField(max_length=200, blank=True, default='')
    source_course_label = models.CharField(max_length=150, blank=True, null=True)
    source_softwares = models.TextField(blank=True, null=True)
    batch = models.ForeignKey('academics.Batch', on_delete=models.SET_NULL, null=True, blank=True, related_name='students')
    documents_url = models.JSONField(default=list, blank=True) # AWS S3 stored document URLs

    # ------------------------------------------------- guardian / emergency
    #: Guardian details captured at the reception desk. `emergency_contact` is retained
    #: for backwards compatibility and is treated as the guardian phone when set.
    guardian_name = models.CharField(max_length=150, blank=True, null=True)
    guardian_phone = models.CharField(max_length=20, blank=True, null=True)
    guardian_relationship = models.CharField(max_length=50, blank=True, null=True)

    # ------------------------------------------------------------- fee terms
    #: Admission lifecycle (see ADMISSION_STATUS_CHOICES).
    admission_status = models.CharField(
        max_length=20, choices=ADMISSION_STATUS_CHOICES,
        default=ADMISSION_PENDING, db_index=True,
    )
    #: Free-text reason captured when admission is cancelled.
    cancellation_reason = models.TextField(blank=True, null=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    #: Free-text reason captured when the record is removed from active views
    #: (soft-deleted). The row and its history are retained.
    deletion_reason = models.TextField(blank=True, null=True)
    deleted_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deleted_student_profiles',
    )

    # Student-specific fee term, in Indian Rupees (INR). `agreed_fee` is the
    # student's agreed/billed fee. It is a *term*, not transaction history:
    # installments, payments, receipts and refunds stay in `finance`, and any
    # per-student customized schedule lives in `finance.StudentFeePlan`.
    # Fees paid / pending balance / next due / fee status are computed live from
    # this term + finance records (see
    # `finance.services.finance_service.FinanceService.student_fee_summary`)
    # and are read-only; no computed total or paid amount is ever stored on the
    # profile. There are no discount/concession/scholarship adjustments on the
    # student profile; legacy adjustments are preserved in
    # `finance.LegacyFeeAdjustment`.
    agreed_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    #: Context or justification for custom fee terms or installment conditions.
    fee_notes = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['reg_no']

    def __init__(self, *args, **kwargs):
        # Backwards compatibility: accept the old `enrollment_number` kwarg.
        if 'enrollment_number' in kwargs and 'reg_no' not in kwargs:
            kwargs['reg_no'] = kwargs.pop('enrollment_number')
        super().__init__(*args, **kwargs)

    #: Deep-link scheme the mobile app registers for check-in scanning.
    QR_SCHEME = 'graphix://student/'

    @property
    def enrollment_number(self) -> str:
        """Backwards-compatible alias for :attr:`reg_no`."""
        return self.reg_no

    @enrollment_number.setter
    def enrollment_number(self, value) -> None:
        self.reg_no = value

    @property
    def qr_payload(self) -> str:
        """Stable identifier encoded in the student's ID card.

        Keyed on the registration number (REG NO) rather than the primary key:
        reg numbers are printed on ID cards and are what reception staff read out
        over the counter, so the code has to survive a re-import of the user table.
        """
        return f'{self.QR_SCHEME}{self.reg_no}'

    @classmethod
    def from_qr_payload(cls, payload: str) -> 'StudentProfile | None':
        """Resolve a scanned payload back to a profile, or ``None`` if foreign.

        The payload carries the reg number; matching is case-insensitive. Cards
        printed before the `enrollment_number` -> `reg_no` rename keep working
        because the printed value itself is unchanged.
        """
        prefix = cls.QR_SCHEME
        if not payload or not payload.startswith(prefix):
            return None
        reg_no = payload[len(prefix):].strip()
        if not reg_no:
            return None
        return cls.objects.filter(
            reg_no__iexact=reg_no,
            is_deleted=False,
        ).select_related(
            'user', 'user__branch', 'batch', 'batch__course', 'batch__branch'
        ).prefetch_related('user__enrolments__course', 'user__enrolments__batch__course', 'user__enrolments__batch__branch').first()

    def __str__(self):
        return f"StudentProfile: {self.user.get_full_name()} ({self.reg_no})"

    @property
    def has_live_enrolment(self) -> bool:
        """True when any live (not soft-deleted, not dropped) enrolment exists.

        A live enrolment is one whose status is ACTIVE or PENDING; DROPPED and
        COMPLETED enrolments are history and do not block lifecycle changes.

        Computed from the already-prefetched ``user.enrolments`` cache when
        available (``prefetch_related('user__enrolments')``), checking
        ``not is_deleted and status in (ACTIVE, PENDING)`` in Python rather
        than issuing a per-row ``.filter(...).exists()`` query that bypasses
        the prefetch cache.
        """
        try:
            enrolments = self.user.enrolments.all()
        except Exception:
            return False
        for enrolment in enrolments:
            if getattr(enrolment, 'is_deleted', False):
                continue
            if enrolment.status in ('ACTIVE', 'PENDING'):
                return True
        return False

    @property
    def is_enrolled(self) -> bool:
        """Enrolled in a live batch (profile-level assignment) or an ACTIVE enrolment."""
        if self.admission_status == self.ADMISSION_ENROLLED:
            return True
        if self.has_live_enrolment:
            return True
        batch = self.batch
        if batch is not None and not getattr(batch, 'is_deleted', False):
            return True
        return False

    @property
    def is_active_student(self) -> bool:
        """Account + admission are active (not cancelled, not removed)."""
        return (
            not self.is_deleted
            and self.user.is_active
            and not getattr(self.user, 'is_deleted', False)
            and self.admission_status != self.ADMISSION_CANCELLED
        )


class TeacherProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='teacher_profile')
    employee_id = models.CharField(max_length=50, unique=True, db_index=True)
    qualification = models.CharField(max_length=200, blank=True, null=True)
    specialization = models.CharField(max_length=200, blank=True, null=True)
    joining_date = models.DateField(auto_now_add=True)

    def __str__(self):
        return f"TeacherProfile: {self.user.get_full_name()} ({self.employee_id})"


class ParentProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='parent_profile')
    occupation = models.CharField(max_length=100, blank=True, null=True)
    relationship_type = models.CharField(max_length=50, default='FATHER') # FATHER, MOTHER, GUARDIAN

    def __str__(self):
        return f"ParentProfile: {self.user.get_full_name()}"


class StudentParent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name='parent_links')
    parent = models.ForeignKey(ParentProfile, on_delete=models.CASCADE, related_name='student_links')
    is_primary = models.BooleanField(default=True)

    class Meta:
        unique_together = ('student', 'parent')

    def __str__(self):
        return f"{self.student.user.username} <-> {self.parent.user.username}"
