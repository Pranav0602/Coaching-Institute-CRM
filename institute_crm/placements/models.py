"""
Placements & HR domain models.

Branch scoping
--------------
Every record is branch-scoped. A `JobOffer` may name a specific `branch` or be
institute-wide (``branch=None``); reads/writes by non-global staff are filtered to
the caller's branch. `PlacementProfile` / `PlacementApplication` belong to a
student and inherit that student's branch scope.

Soft delete & audit
-------------------
All models inherit :class:`institute_crm.utils.BaseModel` (UUID pk, timestamps,
`version`, `is_deleted`). Service methods write audit rows through
:mod:`institute_crm.audit`.
"""
from __future__ import annotations

import uuid

from django.db import models

from institute_crm.utils import BaseModel


class JobOffer(BaseModel):
    """A placement opportunity (job / internship / apprenticeship) posted by HR."""

    FULL_TIME = "FULL_TIME"
    INTERNSHIP = "INTERNSHIP"
    APPRENTICESHIP = "APPRENTICESHIP"
    JOB_TYPE_CHOICES = [
        (FULL_TIME, "Full Time"),
        (INTERNSHIP, "Internship"),
        (APPRENTICESHIP, "Apprenticeship"),
    ]

    ONSITE = "ONSITE"
    HYBRID = "HYBRID"
    REMOTE = "REMOTE"
    WORK_MODE_CHOICES = [
        (ONSITE, "Onsite"),
        (HYBRID, "Hybrid"),
        (REMOTE, "Remote"),
    ]

    STATUS_DRAFT = "DRAFT"
    STATUS_OPEN = "OPEN"
    STATUS_CLOSED = "CLOSED"
    STATUS_COMPLETED = "COMPLETED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_OPEN, "Open"),
        (STATUS_CLOSED, "Closed"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company_name = models.CharField(max_length=200)
    job_title = models.CharField(max_length=200)
    job_type = models.CharField(max_length=20, choices=JOB_TYPE_CHOICES, default=FULL_TIME, db_index=True)
    location = models.CharField(max_length=200, blank=True, default="")
    work_mode = models.CharField(max_length=20, choices=WORK_MODE_CHOICES, default=ONSITE)
    #: Annual compensation (CTC) for full-time / apprenticeship roles, INR.
    package_ctc = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    #: Stipend for internships / apprenticeships, INR (per month unless noted).
    stipend = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    description = models.TextField(blank=True, default="")
    #: List of required skills (strings). JSON list keeps it simple and searchable.
    skills_required = models.JSONField(default=list, blank=True)
    application_deadline = models.DateTimeField(null=True, blank=True, db_index=True)
    drive_date = models.DateTimeField(null=True, blank=True, db_index=True)
    external_apply_url = models.URLField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)

    #: Nullable for institute-wide offers; a specific branch otherwise.
    branch = models.ForeignKey(
        "accounts.Branch", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="job_offers",
    )
    target_courses = models.ManyToManyField(
        "academics.Course", blank=True, related_name="job_offers",
    )
    target_batches = models.ManyToManyField(
        "academics.Batch", blank=True, related_name="job_offers",
    )
    #: Optional minimum attendance percentage (0-100) for eligibility.
    min_attendance_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True, null=True)
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_job_offers",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"JobOffer: {self.company_name} - {self.job_title} [{self.status}]"


class PlacementProfile(BaseModel):
    """Placement profile, 1:1 with ``users_profiles.StudentProfile``."""

    SEEKING = "SEEKING"
    INTERVIEWING = "INTERVIEWING"
    PLACED = "PLACED"
    NOT_INTERESTED = "NOT_INTERESTED"
    OPTED_OUT = "OPTED_OUT"
    PLACEMENT_STATUS_CHOICES = [
        (SEEKING, "Seeking"),
        (INTERVIEWING, "Interviewing"),
        (PLACED, "Placed"),
        (NOT_INTERESTED, "Not Interested"),
        (OPTED_OUT, "Opted Out"),
    ]

    student = models.OneToOneField(
        "users_profiles.StudentProfile", on_delete=models.CASCADE,
        related_name="placement_profile",
    )
    placement_status = models.CharField(
        max_length=20, choices=PLACEMENT_STATUS_CHOICES, default=SEEKING, db_index=True,
    )
    #: Whether the student is currently placement-eligible. Students opt in;
    #: staff / HR can override.
    is_placement_eligible = models.BooleanField(default=True, db_index=True)
    resume_url = models.URLField(max_length=500, blank=True, null=True)
    portfolio_url = models.URLField(max_length=500, blank=True, null=True)
    linkedin_url = models.URLField(max_length=500, blank=True, null=True)
    skills_summary = models.TextField(blank=True, null=True)
    #: List of preferred role titles (strings).
    preferred_roles = models.JSONField(default=list, blank=True)
    #: List of preferred locations (strings).
    preferred_locations = models.JSONField(default=list, blank=True)

    #: Filled when the student is marked placed (SELECTED/PLACED) or manually by HR.
    placed_company = models.CharField(max_length=200, blank=True, null=True)
    placed_role = models.CharField(max_length=200, blank=True, null=True)
    placed_package = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    placed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"PlacementProfile: {self.student.reg_no} [{self.placement_status}]"


class PlacementApplication(BaseModel):
    """A student's interest / application against a `JobOffer`."""

    INTERESTED = "INTERESTED"
    APPLIED = "APPLIED"
    SHORTLISTED = "SHORTLISTED"
    INTERVIEW_SCHEDULED = "INTERVIEW_SCHEDULED"
    SELECTED = "SELECTED"
    OFFER_ACCEPTED = "OFFER_ACCEPTED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"
    STATUS_CHOICES = [
        (INTERESTED, "Interested"),
        (APPLIED, "Applied"),
        (SHORTLISTED, "Shortlisted"),
        (INTERVIEW_SCHEDULED, "Interview Scheduled"),
        (SELECTED, "Selected"),
        (OFFER_ACCEPTED, "Offer Accepted"),
        (REJECTED, "Rejected"),
        (WITHDRAWN, "Withdrawn"),
    ]
    #: Statuses a student can never self-set; HR-only transitions.
    HR_ONLY_STATUSES = (SHORTLISTED, INTERVIEW_SCHEDULED, SELECTED, OFFER_ACCEPTED, REJECTED)
    #: Statuses that count as "applied" (not merely bookmarked, not withdrawn).
    APPLIED_STATUSES = (APPLIED, SHORTLISTED, INTERVIEW_SCHEDULED, SELECTED, OFFER_ACCEPTED, REJECTED, WITHDRAWN)

    student = models.ForeignKey(
        "users_profiles.StudentProfile", on_delete=models.CASCADE,
        related_name="placement_applications",
    )
    job_offer = models.ForeignKey(JobOffer, on_delete=models.CASCADE, related_name="applications")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=INTERESTED, db_index=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    interview_date = models.DateTimeField(null=True, blank=True)
    #: Student-facing note.
    remarks = models.TextField(blank=True, null=True)
    #: HR-only note.
    hr_notes = models.TextField(blank=True, null=True)
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="updated_placement_applications",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "job_offer"],
                condition=models.Q(is_deleted=False),
                name="uniq_live_application_student_offer",
            ),
        ]

    def __str__(self):
        return f"Application: {self.student.reg_no} -> {self.job_offer_id} [{self.status}]"


#: Alias: the requirement names this ``StudentPlacementApplication``.
StudentPlacementApplication = PlacementApplication


class PlacementAlert(BaseModel):
    """History of a placement alert campaign fanned out to one or more batches."""

    job_offer = models.ForeignKey(
        JobOffer, on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts",
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    channel = models.CharField(max_length=20, default="IN_APP")
    target_audience = models.CharField(max_length=20, default="STUDENTS")
    #: Batches that were notified (live rows at send time).
    batches = models.ManyToManyField("academics.Batch", blank=True, related_name="placement_alerts")
    #: Per-batch dispatch snapshot: [{batch_id, batch_name, recipient_count, campaign_id, sent_at}].
    dispatches = models.JSONField(default=list, blank=True)
    #: CommunicationService campaign ids, one per batch.
    campaign_ids = models.JSONField(default=list, blank=True)
    recipient_count = models.PositiveIntegerField(default=0)
    sent_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sent_placement_alerts",
    )
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self):
        return f"PlacementAlert: {self.title} ({self.recipient_count} recipients)"
