"""Request validation + response shaping for the placements app."""
from __future__ import annotations

from rest_framework import serializers

from placements.models import JobOffer, PlacementAlert, PlacementApplication, PlacementProfile


class JobOfferSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    target_courses = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    target_batches = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    target_course_titles = serializers.SerializerMethodField()
    target_batch_names = serializers.SerializerMethodField()
    eligible_students_count = serializers.SerializerMethodField()
    applicants_count = serializers.SerializerMethodField()
    interested_count = serializers.SerializerMethodField()

    class Meta:
        model = JobOffer
        fields = [
            "id", "company_name", "job_title", "job_type", "location", "work_mode",
            "package_ctc", "stipend", "description", "skills_required",
            "application_deadline", "drive_date", "external_apply_url", "status",
            "branch", "branch_name", "target_courses", "target_batches",
            "target_course_titles", "target_batch_names", "min_attendance_pct",
            "notes", "created_by", "created_by_name",
            "eligible_students_count", "applicants_count", "interested_count",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

    def get_created_by_name(self, obj) -> str | None:
        user = obj.created_by
        if user is None:
            return None
        return user.get_full_name() or user.username

    def get_target_course_titles(self, obj) -> list[str]:
        return [c.title for c in obj.target_courses.all() if not c.is_deleted]

    def get_target_batch_names(self, obj) -> list[str]:
        return [b.name for b in obj.target_batches.all() if not b.is_deleted]

    def get_eligible_students_count(self, obj) -> int | None:
        # Only computed for management views; list endpoints can opt in.
        if self.context.get("with_eligible_counts"):
            from placements.services import PlacementService
            actor = self.context.get("request").user if self.context.get("request") else None
            return len(PlacementService.eligible_student_list(actor, obj))
        return self.context.get("eligible_counts", {}).get(str(obj.pk))

    def get_applicants_count(self, obj) -> int:
        counts = self.context.get("applicant_counts")
        if counts is not None:
            return counts.get(str(obj.pk), {}).get("applicants", 0)
        from placements.services import PlacementService
        return PlacementService.offer_summary(obj)["applicants_count"]

    def get_interested_count(self, obj) -> int:
        counts = self.context.get("applicant_counts")
        if counts is not None:
            return counts.get(str(obj.pk), {}).get("interested", 0)
        from placements.services import PlacementService
        return PlacementService.offer_summary(obj)["interested_count"]


class JobOfferWriteSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    job_title = serializers.CharField(max_length=200)
    job_type = serializers.ChoiceField(choices=JobOffer.JOB_TYPE_CHOICES, required=False, default=JobOffer.FULL_TIME)
    location = serializers.CharField(required=False, allow_blank=True, default="")
    work_mode = serializers.ChoiceField(choices=JobOffer.WORK_MODE_CHOICES, required=False, default=JobOffer.ONSITE)
    package_ctc = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=0)
    stipend = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=0)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    skills_required = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    application_deadline = serializers.DateTimeField(required=False, allow_null=True)
    drive_date = serializers.DateTimeField(required=False, allow_null=True)
    external_apply_url = serializers.URLField(required=False, allow_blank=True, allow_null=True, max_length=500)
    status = serializers.ChoiceField(choices=JobOffer.STATUS_CHOICES, required=False, default=JobOffer.STATUS_DRAFT)
    branch = serializers.UUIDField(required=False, allow_null=True)
    target_courses = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    target_batches = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    min_attendance_pct = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True, min_value=0, max_value=100)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class JobOfferUpdateSerializer(JobOfferWriteSerializer):
    company_name = serializers.CharField(max_length=200, required=False)
    job_title = serializers.CharField(max_length=200, required=False)


class PlacementProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlacementProfile
        fields = [
            "id", "student", "placement_status", "is_placement_eligible",
            "resume_url", "portfolio_url", "linkedin_url", "skills_summary",
            "preferred_roles", "preferred_locations",
            "placed_company", "placed_role", "placed_package", "placed_at",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "student", "created_at", "updated_at"]


class PlacementProfileWriteSerializer(serializers.Serializer):
    placement_status = serializers.ChoiceField(choices=PlacementProfile.PLACEMENT_STATUS_CHOICES, required=False)
    is_placement_eligible = serializers.BooleanField(required=False)
    resume_url = serializers.URLField(required=False, allow_blank=True, allow_null=True, max_length=500)
    portfolio_url = serializers.URLField(required=False, allow_blank=True, allow_null=True, max_length=500)
    linkedin_url = serializers.URLField(required=False, allow_blank=True, allow_null=True, max_length=500)
    skills_summary = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    preferred_roles = serializers.ListField(child=serializers.CharField(), required=False)
    preferred_locations = serializers.ListField(child=serializers.CharField(), required=False)
    placed_company = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=200)
    placed_role = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=200)
    placed_package = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=0)
    placed_at = serializers.DateTimeField(required=False, allow_null=True)


class PlacementApplicationSerializer(serializers.ModelSerializer):
    student_reg_no = serializers.CharField(source="student.reg_no", read_only=True)
    student_name = serializers.SerializerMethodField()
    student_user_id = serializers.CharField(source="student.user_id", read_only=True)
    student_branch = serializers.SerializerMethodField()
    job_offer = JobOfferSerializer(read_only=True)
    updated_by_name = serializers.SerializerMethodField()
    placement_status = serializers.SerializerMethodField()
    is_placement_eligible = serializers.SerializerMethodField()
    attendance_pct = serializers.SerializerMethodField()
    batch_name = serializers.SerializerMethodField()

    class Meta:
        model = PlacementApplication
        fields = [
            "id", "student", "student_reg_no", "student_name", "student_user_id",
            "student_branch", "batch_name", "job_offer", "status", "applied_at",
            "interview_date", "remarks", "hr_notes", "updated_by", "updated_by_name",
            "placement_status", "is_placement_eligible", "attendance_pct",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "student", "job_offer", "applied_at", "updated_by", "created_at", "updated_at"]

    def get_student_name(self, obj) -> str:
        return obj.student.user.get_full_name() or obj.student.user.username

    def get_student_branch(self, obj) -> str | None:
        from placements.services import PlacementService
        branch_id = PlacementService.student_branch_id(obj.student)
        return str(branch_id) if branch_id else None

    def get_updated_by_name(self, obj) -> str | None:
        user = obj.updated_by
        if user is None:
            return None
        return user.get_full_name() or user.username

    def get_placement_status(self, obj) -> str:
        p = obj.student.placement_profile if hasattr(obj.student, "placement_profile") else None
        try:
            p = obj.student.placement_profile
        except Exception:
            p = None
        return p.placement_status if p else PlacementProfile.SEEKING

    def get_is_placement_eligible(self, obj) -> bool:
        try:
            p = obj.student.placement_profile
        except Exception:
            p = None
        return p.is_placement_eligible if p else True

    def get_attendance_pct(self, obj) -> float | None:
        from placements.services import PlacementService
        return PlacementService.attendance_percentage(obj.student.user)

    def get_batch_name(self, obj) -> str | None:
        return obj.student.batch.name if obj.student.batch_id and obj.student.batch else None


class PlacementSummarySerializer(serializers.Serializer):
    """Response shape for ``StudentPlacementViewSet.placement_summary``.

    Mirrors ``PlacementService.placement_summary_for_student``. Schema-only:
    the view returns the service dict directly; no runtime serialization change.
    """

    placement_status = serializers.CharField(allow_null=True)
    is_placement_eligible = serializers.BooleanField()
    resume_url = serializers.CharField(allow_null=True)
    portfolio_url = serializers.CharField(allow_null=True)
    linkedin_url = serializers.CharField(allow_null=True)
    skills_summary = serializers.CharField(allow_null=True)
    preferred_roles = serializers.ListField(child=serializers.CharField())
    preferred_locations = serializers.ListField(child=serializers.CharField())
    placed_company = serializers.CharField(allow_null=True)
    placed_role = serializers.CharField(allow_null=True)
    placed_package = serializers.CharField(allow_null=True)
    placed_at = serializers.DateTimeField(allow_null=True)
    eligible_offers = JobOfferSerializer(many=True)
    interested_offers = JobOfferSerializer(many=True)
    applied_offers = PlacementApplicationSerializer(many=True)
    eligible_offers_count = serializers.IntegerField()
    interested_offers_count = serializers.IntegerField()
    applied_offers_count = serializers.IntegerField()


class PlacementApplicationStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=PlacementApplication.STATUS_CHOICES, required=False)
    interview_date = serializers.DateTimeField(required=False, allow_null=True)
    hr_notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    applied_at = serializers.DateTimeField(required=False, allow_null=True)


class PlacementAlertSerializer(serializers.ModelSerializer):
    batch_ids = serializers.SerializerMethodField()
    batch_names = serializers.SerializerMethodField()
    sent_by_name = serializers.SerializerMethodField()
    job_offer_title = serializers.SerializerMethodField()

    class Meta:
        model = PlacementAlert
        fields = [
            "id", "job_offer", "job_offer_title", "title", "message", "channel",
            "target_audience", "batch_ids", "batch_names", "dispatches",
            "campaign_ids", "recipient_count", "sent_by", "sent_by_name", "sent_at",
        ]
        read_only_fields = fields

    def get_batch_ids(self, obj) -> list[str]:
        return [str(b.pk) for b in obj.batches.all()]

    def get_batch_names(self, obj) -> list[str]:
        return [b.name for b in obj.batches.all()]

    def get_sent_by_name(self, obj) -> str | None:
        user = obj.sent_by
        if user is None:
            return None
        return user.get_full_name() or user.username

    def get_job_offer_title(self, obj) -> str | None:
        offer = obj.job_offer
        if offer is None:
            return None
        return f"{offer.company_name} - {offer.job_title}"


class SendBatchAlertSerializer(serializers.Serializer):
    batch_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)
    title = serializers.CharField(max_length=200)
    message = serializers.CharField()
    channel = serializers.ChoiceField(choices=["IN_APP", "EMAIL", "SMS", "WHATSAPP", "ALL"], default="IN_APP")
    target_audience = serializers.ChoiceField(choices=["STUDENTS", "PARENTS", "ALL"], default="STUDENTS")
    job_offer_id = serializers.UUIDField(required=False, allow_null=True)
    template_key = serializers.CharField(required=False, allow_blank=True, default="")
    template_parameters = serializers.DictField(required=False, default=dict)
