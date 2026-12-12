import re
from typing import Any

from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from users_profiles.models import StudentProfile, TeacherProfile, ParentProfile, StudentParent
from accounts.serializers import UserSerializer

class GuardianSerializer(serializers.Serializer):
    """Shape of `StudentProfileSerializer.guardian`."""

    name = serializers.CharField(allow_null=True)
    phone = serializers.CharField(allow_null=True)
    relationship = serializers.CharField(allow_null=True)


class BatchSummarySerializer(serializers.Serializer):
    """Deterministic batch-grouping entry (source: academics.CourseEnrolment)."""

    id = serializers.CharField(allow_null=True)
    name = serializers.CharField(allow_null=True)
    code = serializers.CharField(allow_null=True)
    course_id = serializers.CharField(allow_null=True)
    course_title = serializers.CharField(allow_null=True)
    course_code = serializers.CharField(allow_null=True)
    branch_id = serializers.CharField(allow_null=True)
    branch_name = serializers.CharField(allow_null=True)
    start_date = serializers.CharField(allow_null=True)
    end_date = serializers.CharField(allow_null=True)
    enrolment_id = serializers.CharField()
    enrolment_status = serializers.CharField()
    enrolled_at = serializers.CharField(allow_null=True)
    # SOFTWARES taught for this enrolment (canonical combined list).
    softwares = serializers.ListField(child=serializers.CharField(), allow_null=True, required=False)


class FeeSummarySerializer(serializers.Serializer):
    """Read-only fee summary from `FinanceService.student_fee_summary`."""

    currency = serializers.CharField()
    agreed_fee = serializers.CharField()
    billed_total = serializers.CharField()
    scheduled_total = serializers.CharField()
    total_paid = serializers.CharField()
    fees_paid = serializers.CharField()
    pending_balance = serializers.CharField()
    outstanding_balance = serializers.CharField()
    fee_notes = serializers.CharField(allow_null=True)
    next_due_date = serializers.CharField(allow_null=True)
    next_due = serializers.CharField(allow_null=True)
    fee_status = serializers.CharField()


class StudentProfileSerializer(serializers.ModelSerializer):
    # Keep the API's existing `id` field while using reg_no as the profile key.
    id = serializers.CharField(source='reg_no', read_only=True)
    user_detail = UserSerializer(source='user', read_only=True)
    batch_name = serializers.CharField(source='batch.name', read_only=True)
    qr_payload = serializers.CharField(read_only=True)

    # System-managed / read-only fields - protected from direct editing.
    reg_no = serializers.CharField(read_only=True)
    enrollment_number = serializers.CharField(source='reg_no', read_only=True)
    user = serializers.PrimaryKeyRelatedField(read_only=True)

    # `college_name` is editable optional text; blank round-trips cleanly and
    # existing clients can omit it. Not linked to `Branch`.
    college_name = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, default='',
        max_length=200,
    )

    # ---- roster columns (workbook headings) -------------------------------
    # BRANCH, REG NO, STUDENT NAME, MOB.NO, COURSE, SOFTWARES. Reuses existing
    # relationships: name/phone from the linked user, branch from user/batch,
    # course from course enrolment; softwares from the course enrolment(s).
    branch_name = serializers.SerializerMethodField()
    branch_code = serializers.SerializerMethodField()
    student_name = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    mobile = serializers.SerializerMethodField()  # MOB.NO alias for `phone`
    course_title = serializers.SerializerMethodField()
    course_code = serializers.SerializerMethodField()
    batch_code = serializers.CharField(source='batch.code', read_only=True)
    softwares = serializers.SerializerMethodField()
    guardian = serializers.SerializerMethodField()

    # ---- branch -------------------------------------------------------------
    # Branch UUID: user.branch_id when set, else batch.branch_id; null when none.
    branch = serializers.SerializerMethodField()

    # ---- admission lifecycle --------------------------------------------
    admission_status = serializers.CharField(read_only=True)
    cancellation_reason = serializers.CharField(read_only=True)
    cancelled_at = serializers.DateTimeField(read_only=True)
    deletion_reason = serializers.CharField(read_only=True)
    is_enrolled = serializers.SerializerMethodField()
    deletion_eligible = serializers.SerializerMethodField()

    # ---- batch groupings (source of truth: academics.CourseEnrolment) -----
    # Deterministic groups; see users_profiles.services.batch_grouping.
    completed_batches = serializers.SerializerMethodField()
    pending_batches = serializers.SerializerMethodField()
    ongoing_batch = serializers.SerializerMethodField()

    # ---- placement (placements app) --------------------------------------
    # Structured placement profile + eligible/interested/applied job offers.
    placement_summary = serializers.SerializerMethodField()

    # ---- student-specific fee terms (INR) ---------------------------------
    # Computed, read-only summary; underlying records stay in `finance`.
    # `total_paid` = Fees Paid; `pending_balance` = Pending Balance;
    # `outstanding_balance` is a deprecated alias of `pending_balance`.
    total_paid = serializers.SerializerMethodField()
    fees_paid = serializers.SerializerMethodField()  # alias of total_paid
    pending_balance = serializers.SerializerMethodField()
    outstanding_balance = serializers.SerializerMethodField()  # deprecated alias
    next_due_date = serializers.SerializerMethodField()
    next_due = serializers.SerializerMethodField()  # alias of next_due_date
    fee_status = serializers.SerializerMethodField()
    fee_summary = serializers.SerializerMethodField()

    class Meta:
        model = StudentProfile
        fields = [
            'id', 'user', 'user_detail', 'reg_no', 'enrollment_number', 'dob',
            'gender', 'blood_group', 'address', 'emergency_contact',
            'secondary_phone', 'course', 'course_code', 'academic_branch',
            'college_name',
            'source_course_label', 'source_softwares', 'batch', 'batch_name',
            'batch_code', 'documents_url', 'qr_payload',
            'guardian_name', 'guardian_phone', 'guardian_relationship', 'guardian',
            'branch', 'branch_name', 'branch_code', 'student_name', 'phone', 'mobile',
            'course_title', 'softwares',
            'agreed_fee', 'fee_notes',
            'completed_batches', 'pending_batches', 'ongoing_batch',
            'total_paid', 'fees_paid', 'pending_balance', 'outstanding_balance',
            'next_due_date', 'next_due', 'fee_status', 'fee_summary', 'created_at',
            'admission_status', 'cancellation_reason', 'cancelled_at',
            'deletion_reason', 'is_enrolled', 'deletion_eligible',
            'placement_summary',
        ]
        read_only_fields = [
            'id', 'reg_no', 'enrollment_number', 'user', 'user_detail', 'qr_payload',
            'branch', 'branch_name', 'branch_code', 'student_name', 'phone', 'mobile',
            'course_code', 'course_title', 'batch_name', 'batch_code', 'softwares',
            'guardian', 'completed_batches', 'pending_batches', 'ongoing_batch',
            'total_paid', 'fees_paid', 'pending_balance', 'outstanding_balance',
            'next_due_date', 'next_due', 'fee_status', 'fee_summary', 'created_at',
            'admission_status', 'cancellation_reason', 'cancelled_at',
            'deletion_reason', 'is_enrolled', 'deletion_eligible',
            'placement_summary',
        ]

    # -- compatibility: accept `enrollment_number` as input alias for `reg_no`
    def to_internal_value(self, data):
        if hasattr(data, 'copy'):
            data = data.copy()
        else:
            data = dict(data)
        if 'reg_no' not in data and 'enrollment_number' in data:
            data['reg_no'] = data.pop('enrollment_number')
        return super().to_internal_value(data)

    # -- roster helpers ------------------------------------------------------
    def _branch(self, obj):
        user_branch = getattr(obj.user, 'branch', None)
        if user_branch is not None:
            return user_branch
        if obj.batch is not None:
            return getattr(obj.batch, 'branch', None)
        return None

    def get_branch(self, obj) -> str | None:
        """Branch UUID: user.branch_id when set, else batch.branch_id."""
        user_branch_id = getattr(obj.user, 'branch_id', None)
        if user_branch_id:
            return str(user_branch_id)
        if obj.batch_id or getattr(obj, 'batch', None) is not None:
            batch_branch_id = getattr(obj.batch, 'branch_id', None)
            if batch_branch_id:
                return str(batch_branch_id)
        return None

    def get_branch_name(self, obj) -> str | None:
        branch = self._branch(obj)
        return getattr(branch, 'name', None)

    def get_branch_code(self, obj) -> str | None:
        branch = self._branch(obj)
        return getattr(branch, 'code', None)

    def get_student_name(self, obj) -> str:
        return obj.user.get_full_name() or obj.user.username

    def get_phone(self, obj) -> str | None:
        return obj.user.phone

    def get_mobile(self, obj) -> str | None:
        return obj.user.phone

    def _enrolments(self, obj):
        try:
            # `.all()` uses the prefetch cache when the queryset prefetched
            # `user__enrolments__course`; otherwise it is a single extra query.
            return [e for e in obj.user.enrolments.all() if not e.is_deleted]
        except Exception:
            return []

    def _course(self, obj):
        enrolments = self._enrolments(obj)
        if enrolments:
            return getattr(enrolments[0], 'course', None)
        if obj.batch is not None and getattr(obj.batch, 'course', None) is not None:
            return obj.batch.course
        return getattr(obj, 'course', None)

    def get_course_title(self, obj) -> str | None:
        return getattr(self._course(obj), 'title', None) or obj.source_course_label

    def get_course_code(self, obj) -> str | None:
        return getattr(self._course(obj), 'code', None)

    def get_is_enrolled(self, obj) -> bool:
        return obj.is_enrolled

    def get_placement_summary(self, obj) -> dict[str, Any]:
        """Structured placement profile + eligible/interested/applied offers."""
        try:
            from placements.services import PlacementService

            return PlacementService.placement_summary_for_student(
                obj,
                offers=self.context.get("placement_offers"),
            )
        except Exception:  # noqa: BLE001 - placement data must never break profile rendering
            return {}

    def get_deletion_eligible(self, obj) -> bool:
        from users_profiles.services.profile_service import ProfileService
        return ProfileService.deletion_blocked_reason(obj) is None

    @extend_schema_field(GuardianSerializer)
    def get_guardian(self, obj):
        """Single guardian block for the profile viewer, with legacy fallbacks."""
        return {
            'name': obj.guardian_name or None,
            'phone': obj.guardian_phone or obj.emergency_contact or None,
            'relationship': obj.guardian_relationship or None,
        }

    def get_softwares(self, obj) -> list[str]:
        softwares: list = []
        for enrolment in self._enrolments(obj):
            for software in (enrolment.softwares or []):
                if software not in softwares:
                    softwares.append(software)
        if not softwares and obj.source_softwares:
            # Preserve a useful roster list while exposing the untouched source
            # cell separately for audit and exact round-tripping.
            softwares = [
                value.strip()
                for value in re.split(r'\s*[+;]\s*', obj.source_softwares)
                if value.strip()
            ]
        return softwares

    # -- fee helpers ---------------------------------------------------------
    def to_representation(self, obj):
        if hasattr(obj, '_fee_summary_cache'):
            obj._fee_summary_cache = None
        try:
            return super().to_representation(obj)
        finally:
            if hasattr(obj, '_fee_summary_cache'):
                obj._fee_summary_cache = None

    def _fee_summary(self, obj):
        # Per-object cache, then bulk-injected map (list views), then single.
        cached = getattr(obj, '_fee_summary_cache', None)
        if cached is None:
            bulk = self.context.get('fee_summaries') if hasattr(self, 'context') else None
            if bulk:
                cached = bulk.get(str(obj.user_id)) or bulk.get(str(getattr(obj.user, 'pk', '')))
            if cached is None:
                from finance.services.finance_service import FinanceService

                cached = FinanceService.student_fee_summary(obj.user)
            obj._fee_summary_cache = cached
        return cached

    def get_total_paid(self, obj) -> str:
        return self._fee_summary(obj)['total_paid']

    def get_fees_paid(self, obj) -> str:
        return self._fee_summary(obj)['total_paid']

    def get_pending_balance(self, obj) -> str:
        return self._fee_summary(obj)['pending_balance']

    def get_outstanding_balance(self, obj) -> str:
        # DEPRECATED alias of `pending_balance`, retained for existing clients.
        return self._fee_summary(obj)['pending_balance']

    def get_next_due_date(self, obj) -> str | None:
        return self._fee_summary(obj)['next_due_date']

    def get_next_due(self, obj) -> str | None:
        return self._fee_summary(obj)['next_due_date']

    def get_fee_status(self, obj) -> str:
        return self._fee_summary(obj)['fee_status']

    @extend_schema_field(FeeSummarySerializer)
    def get_fee_summary(self, obj) -> dict[str, Any]:
        return self._fee_summary(obj)

    # -- batch groupings -----------------------------------------------------
    def _batch_groups(self, obj):
        cached = getattr(obj, '_batch_groups_cache', None)
        if cached is None:
            from users_profiles.services.batch_grouping import batch_groups

            cached = batch_groups(obj)
            obj._batch_groups_cache = cached
        return cached

    @extend_schema_field(BatchSummarySerializer(many=True))
    def get_completed_batches(self, obj):
        return self._batch_groups(obj)['completed_batches']

    @extend_schema_field(BatchSummarySerializer(many=True))
    def get_pending_batches(self, obj):
        return self._batch_groups(obj)['pending_batches']

    @extend_schema_field(BatchSummarySerializer(allow_null=True))
    def get_ongoing_batch(self, obj):
        return self._batch_groups(obj)['ongoing_batch']


class TeacherProfileSerializer(serializers.ModelSerializer):
    user_detail = UserSerializer(source='user', read_only=True)

    class Meta:
        model = TeacherProfile
        fields = ['id', 'user', 'user_detail', 'employee_id', 'qualification', 'specialization', 'joining_date']


class ParentProfileSerializer(serializers.ModelSerializer):
    user_detail = UserSerializer(source='user', read_only=True)

    class Meta:
        model = ParentProfile
        fields = ['id', 'user', 'user_detail', 'occupation', 'relationship_type']
