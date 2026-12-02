"""
Placement business logic.

Everything is server-enforced: role checks + branch scoping + eligibility are
re-validated here, not in the view layer, and every mutation is audited inside
the same transaction. Unauthorized callers get
:class:`~institute_crm.exceptions.PermissionDeniedError`; out-of-scope or missing
records raise :class:`~institute_crm.exceptions.NotFoundError` so ids cannot be
probed.
"""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from accounts.models import Branch, Role, User
from academics.models import Attendance, Batch, Course, CourseEnrolment
from institute_crm import audit
from institute_crm.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationFailed
from institute_crm.scoping import is_global
from institute_crm.utils import active
from placements.models import JobOffer, PlacementAlert, PlacementApplication, PlacementProfile
from users_profiles.models import StudentProfile

logger = logging.getLogger("institute_crm.placements")

#: Roles that may manage job offers, applicants, alerts and student placement data.
PLACEMENT_MANAGER_ROLES = (Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.HR)

#: Enrolment statuses that count as "enrolled/completed" for eligibility matching.
_ELIGIBLE_ENROLMENT_STATUSES = (
    CourseEnrolment.STATUS_ACTIVE,
    CourseEnrolment.STATUS_PENDING,
    CourseEnrolment.STATUS_COMPLETED,
)

#: Fields a student may update on their own placement profile.
STUDENT_EDITABLE_PLACEMENT_FIELDS = (
    "resume_url",
    "portfolio_url",
    "linkedin_url",
    "skills_summary",
    "preferred_roles",
    "preferred_locations",
    "is_placement_eligible",  # opt-in toggle
    "placement_status",  # limited below: cannot self-set PLACED etc.
)
#: placement_status values a student may set on their own profile.
STUDENT_SETTABLE_PLACEMENT_STATUSES = (
    PlacementProfile.SEEKING,
    PlacementProfile.NOT_INTERESTED,
    PlacementProfile.OPTED_OUT,
)

#: Fields HR / staff may update on any student's placement profile.
STAFF_EDITABLE_PLACEMENT_FIELDS = STUDENT_EDITABLE_PLACEMENT_FIELDS + (
    "placement_status",
    "is_placement_eligible",
    "placed_company",
    "placed_role",
    "placed_package",
    "placed_at",
)

#: HR-settable application statuses.
HR_SETTABLE_APPLICATION_STATUSES = (
    PlacementApplication.APPLIED,
    PlacementApplication.SHORTLISTED,
    PlacementApplication.INTERVIEW_SCHEDULED,
    PlacementApplication.SELECTED,
    PlacementApplication.OFFER_ACCEPTED,
    PlacementApplication.REJECTED,
    PlacementApplication.WITHDRAWN,
    PlacementApplication.INTERESTED,
)


def _role_code(actor) -> str | None:
    return getattr(actor, "role_code", None)


def is_placement_manager(actor) -> bool:
    """Super Admin / Branch Admin / HR (superusers always pass)."""
    if actor is None or not getattr(actor, "is_authenticated", False):
        return False
    if getattr(actor, "is_superuser", False):
        return True
    return _role_code(actor) in PLACEMENT_MANAGER_ROLES


def assert_placement_manager(actor) -> None:
    if not is_placement_manager(actor):
        raise PermissionDeniedError(
            "Only HR, Branch Admins and Super Admins can manage placements.",
            code="role_not_permitted",
        )


def _actor_branch_id(actor):
    return getattr(actor, "branch_id", None)


def _offer_branch_id(offer: JobOffer):
    return offer.branch_id


class PlacementService:
    # ------------------------------------------------------------ scoping

    @staticmethod
    def scoped_offers(actor) -> QuerySet[JobOffer]:
        """Job offers visible to the caller.

        Non-global callers see offers for their own branch plus institute-wide
        offers; a non-global caller with no branch sees only institute-wide
        offers. Never another branch's offer.
        """
        qs = active(JobOffer).select_related("branch", "created_by").prefetch_related(
            "target_courses", "target_batches",
        )
        if is_global(actor):
            return qs
        branch_id = _actor_branch_id(actor)
        scope = Q(branch__isnull=True)
        if branch_id:
            scope |= Q(branch_id=branch_id)
        return qs.filter(scope)

    @staticmethod
    def get_offer(actor, offer_id, *, for_management: bool = False) -> JobOffer:
        """Fetch one offer inside the caller's scope; 404 otherwise."""
        qs = PlacementService.scoped_offers(actor)
        if for_management:
            # Managers manage offers in their branch scope; drafts included.
            pass
        offer = qs.filter(pk=offer_id).first()
        if offer is None:
            raise NotFoundError("Job offer not found.", code="job_offer_not_found")
        return offer

    @staticmethod
    def assert_offer_in_scope(actor, offer: JobOffer) -> None:
        """Write-side guard: an offer for another branch cannot be touched."""
        if is_global(actor):
            return
        own = _actor_branch_id(actor)
        if not own:
            raise PermissionDeniedError(
                "Your account is not assigned to a branch.",
                code="no_branch_assigned",
            )
        if offer.branch_id is not None and str(offer.branch_id) != str(own):
            raise PermissionDeniedError(
                "That job offer belongs to another branch.",
                code="cross_branch_denied",
            )
        # Institute-wide offers are only manageable by global admins.
        if offer.branch_id is None and not is_global(actor):
            raise PermissionDeniedError(
                "Institute-wide offers can only be managed by Super Admins.",
                code="cross_branch_denied",
            )

    @staticmethod
    def assert_batch_in_scope(actor, batch: Batch) -> None:
        if is_global(actor):
            return
        own = _actor_branch_id(actor)
        if not own:
            raise PermissionDeniedError(
                "Your account is not assigned to a branch.", code="no_branch_assigned",
            )
        if str(batch.branch_id) != str(own):
            raise PermissionDeniedError(
                "That batch belongs to another branch.", code="cross_branch_denied",
            )

    # ------------------------------------------------------- eligibility

    @staticmethod
    def student_branch_id(student: StudentProfile):
        branch_id = getattr(student.user, "branch_id", None)
        if branch_id:
            return branch_id
        if student.batch_id:
            batch = student.batch
            if batch is not None:
                return batch.branch_id
        return None

    @staticmethod
    def _live_enrolments(student: StudentProfile) -> list:
        """Live enrolments for a student, using the prefetch cache when available."""
        try:
            enrolments = list(student.user.enrolments.all())
        except Exception:
            enrolments = list(
                CourseEnrolment.objects.filter(student_id=student.user_id, is_deleted=False)
            )
        return [
            e for e in enrolments
            if not getattr(e, "is_deleted", False) and e.status in _ELIGIBLE_ENROLMENT_STATUSES
        ]

    @staticmethod
    def student_course_ids(student: StudentProfile) -> set:
        ids = set()
        if student.course_id:
            ids.add(student.course_id)
        if student.batch_id and student.batch is not None and student.batch.course_id:
            ids.add(student.batch.course_id)
        ids.update(e.course_id for e in PlacementService._live_enrolments(student))
        return ids

    @staticmethod
    def student_batch_ids(student: StudentProfile) -> set:
        ids = set()
        if student.batch_id:
            ids.add(student.batch_id)
        ids.update(e.batch_id for e in PlacementService._live_enrolments(student))
        return ids

    @staticmethod
    def attendance_percentage(user) -> float | None:
        """Overall attendance percentage for a student, or None when nothing marked.

        Late counts as attended; excused is removed from the denominator (matches
        `academics.AttendanceService.student_summary`).
        """
        marks = Attendance.objects.filter(student_id=user.pk, is_deleted=False)
        totals = marks.aggregate(
            total=Count("id"),
            present=Count("id", filter=Q(status="PRESENT")),
            late=Count("id", filter=Q(status="LATE")),
            excused=Count("id", filter=Q(status="EXCUSED")),
        )
        total = totals["total"] or 0
        countable = total - (totals["excused"] or 0)
        if countable <= 0:
            return None
        attended = (totals["present"] or 0) + (totals["late"] or 0)
        return round(attended / countable * 100, 2)

    @staticmethod
    def student_eligible(offer: JobOffer, student: StudentProfile) -> bool:
        """Eligibility rule.

        A student is eligible for an OPEN offer iff:
          * the offer is not soft-deleted and its status is OPEN;
          * it matches their branch (or is institute-wide);
          * it matches their enrolled/completed course or batch
            (no targets => any student in scope);
          * optional minimum attendance is met;
          * the student's placement profile is placement-eligible.
        """
        if offer.is_deleted or offer.status != JobOffer.STATUS_OPEN:
            return False

        offer_branch = _offer_branch_id(offer)
        if offer_branch is not None and str(offer_branch) != str(PlacementService.student_branch_id(student)):
            return False

        target_course_ids = {str(c.pk) for c in offer.target_courses.all() if not c.is_deleted}
        target_batch_ids = {str(b.pk) for b in offer.target_batches.all() if not b.is_deleted}
        if target_course_ids or target_batch_ids:
            student_courses = {str(c) for c in PlacementService.student_course_ids(student)}
            student_batches = {str(b) for b in PlacementService.student_batch_ids(student)}
            if not (student_courses & target_course_ids) and not (student_batches & target_batch_ids):
                return False

        if offer.min_attendance_pct is not None:
            pct = PlacementService.attendance_percentage(student.user)
            if pct is None or pct < float(offer.min_attendance_pct):
                return False

        profile = PlacementService.get_placement_profile(student, create=False)
        if profile is not None and not profile.is_placement_eligible:
            return False

        return True

    @staticmethod
    def eligible_student_list(actor, offer: JobOffer) -> list[StudentProfile]:
        qs = (
            active(StudentProfile)
            .select_related("user", "user__branch", "batch", "batch__branch", "course")
            .prefetch_related("user__enrolments")
        )
        if offer.branch_id is not None:
            qs = qs.filter(
                Q(user__branch_id=offer.branch_id) | Q(batch__branch_id=offer.branch_id, batch__is_deleted=False)
            ).distinct()
        if not is_global(actor):
            own = _actor_branch_id(actor)
            if own:
                qs = qs.filter(
                    Q(user__branch_id=own) | Q(batch__branch_id=own, batch__is_deleted=False)
                ).distinct()
            else:
                return []
        return [s for s in qs if PlacementService.student_eligible(offer, s)]

    # ------------------------------------------------- placement profile

    @staticmethod
    def get_placement_profile(student: StudentProfile, *, create: bool = True) -> PlacementProfile | None:
        """Fetch the 1:1 placement profile, honouring prefetch caches."""
        profile = None
        try:
            profile = student.placement_profile
        except PlacementProfile.DoesNotExist:
            profile = None
        except AttributeError:
            profile = None
        if profile is not None and getattr(profile, "is_deleted", False):
            profile = None
        # NOTE: no manual fallback query - the reverse-one-to-one descriptor
        # already reads the database when no prefetch cache is present and
        # caches absence, so a miss means there is genuinely no profile.
        if profile is None and create:
            profile = PlacementProfile.objects.create(student=student)
        return profile

    @staticmethod
    def _clean_url_field(value: Any) -> str | None:
        if value in (None, ""):
            return None
        return str(value).strip()

    @staticmethod
    def _clean_str_list(value: Any) -> list[str]:
        if value in (None, ""):
            return []
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(v).strip() for v in value if str(v).strip()]
        raise ValidationFailed("Expected a list of strings.", code="invalid_list")

    @staticmethod
    def _clean_decimal(value: Any, field: str) -> Decimal | None:
        if value in (None, ""):
            return None
        try:
            dec = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationFailed(f"{field} must be a number.", field_errors={field: ["Enter a valid amount."]})
        if dec < 0:
            raise ValidationFailed(f"{field} cannot be negative.", field_errors={field: ["Enter a value of zero or more."]})
        return dec

    @staticmethod
    def _assert_student_scope(actor, student: StudentProfile) -> None:
        """A non-global caller may only touch students in their own branch."""
        if is_global(actor):
            return
        own = _actor_branch_id(actor)
        if not own:
            raise PermissionDeniedError("Your account is not assigned to a branch.", code="no_branch_assigned")
        if str(PlacementService.student_branch_id(student)) != str(own):
            raise NotFoundError("Student not found.", code="student_not_found")

    @staticmethod
    def get_student_for_actor(actor, reg_no: str, *, require_manager: bool = True) -> StudentProfile:
        student = active(StudentProfile).filter(reg_no=reg_no).select_related("user", "batch").first()
        if student is None:
            raise NotFoundError("Student not found.", code="student_not_found")
        if require_manager:
            assert_placement_manager(actor)
            PlacementService._assert_student_scope(actor, student)
        return student

    # ----------------------------------------------------- student views

    @staticmethod
    def _own_student(actor) -> StudentProfile:
        if _role_code(actor) != Role.STUDENT:
            raise PermissionDeniedError("Only students have a placement profile here.", code="role_not_permitted")
        student = active(StudentProfile).filter(user_id=actor.pk).first()
        if student is None:
            raise NotFoundError("No student profile is linked to this account.", code="student_not_found")
        return student

    @staticmethod
    def eligible_offers_for_student(actor) -> list[JobOffer]:
        student = PlacementService._own_student(actor)
        offers = PlacementService.scoped_offers(actor).filter(status=JobOffer.STATUS_OPEN)
        return [o for o in offers if PlacementService.student_eligible(o, student)]

    @staticmethod
    def interested_offers_for_student(actor) -> QuerySet[PlacementApplication]:
        student = PlacementService._own_student(actor)
        return (
            active(PlacementApplication)
            .filter(student=student, status=PlacementApplication.INTERESTED)
            .select_related("job_offer", "job_offer__branch")
            .order_by("-created_at")
        )

    @staticmethod
    def applied_offers_for_student(actor) -> QuerySet[PlacementApplication]:
        student = PlacementService._own_student(actor)
        return (
            active(PlacementApplication)
            .filter(student=student, status__in=PlacementApplication.APPLIED_STATUSES)
            .select_related("job_offer", "job_offer__branch")
            .order_by("-applied_at", "-created_at")
        )

    # -------------------------------------------------- student actions

    @staticmethod
    def _get_open_offer_for_student(actor, offer_id, student: StudentProfile) -> JobOffer:
        offer = PlacementService.scoped_offers(actor).filter(pk=offer_id).first()
        if offer is None:
            raise NotFoundError("Job offer not found.", code="job_offer_not_found")
        return offer

    @staticmethod
    @transaction.atomic
    def mark_interested(actor, offer_id, *, ip_address: str | None = None) -> PlacementApplication:
        student = PlacementService._own_student(actor)
        offer = PlacementService._get_open_offer_for_student(actor, offer_id, student)
        if offer.status != JobOffer.STATUS_OPEN:
            raise ValidationFailed("This offer is not open.", code="offer_not_open")
        if not PlacementService.student_eligible(offer, student):
            raise PermissionDeniedError("You are not eligible for this offer.", code="not_eligible")

        app = active(PlacementApplication).filter(student=student, job_offer=offer).first()
        if app is None:
            # A soft-deleted row may still occupy the unique slot; revive it.
            app = PlacementApplication.objects.filter(student=student, job_offer=offer).first()
        if app is not None and app.pk is not None and app.status == PlacementApplication.INTERESTED and not app.is_deleted:
            return app  # idempotent
        if app is not None and app.pk is not None and app.status in (
            PlacementApplication.APPLIED, PlacementApplication.SHORTLISTED,
            PlacementApplication.INTERVIEW_SCHEDULED, PlacementApplication.SELECTED,
            PlacementApplication.OFFER_ACCEPTED,
        ) and not app.is_deleted:
            raise ConflictError("You have already applied to this offer.", code="already_applied")
        if app is None:
            app = PlacementApplication(student=student, job_offer=offer)
        app.is_deleted = False
        app.deleted_at = None
        app.status = PlacementApplication.INTERESTED
        app.updated_by = actor
        app.save()
        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=app, model_name="PlacementApplication",
            changes={"status": PlacementApplication.INTERESTED, "offer": str(offer.pk)}, ip_address=ip_address,
        )
        return app

    @staticmethod
    @transaction.atomic
    def unmark_interested(actor, offer_id, *, ip_address: str | None = None) -> None:
        student = PlacementService._own_student(actor)
        app = (
            active(PlacementApplication)
            .filter(student=student, job_offer_id=offer_id, status=PlacementApplication.INTERESTED)
            .first()
        )
        if app is None:
            raise NotFoundError("No saved interest found for this offer.", code="not_found")
        app.soft_delete()
        audit.record_audit(
            actor=actor, action=audit.DELETE, instance=app, model_name="PlacementApplication",
            changes={"status": PlacementApplication.INTERESTED, "unmarked": True}, ip_address=ip_address,
        )

    @staticmethod
    @transaction.atomic
    def apply(actor, offer_id, *, remarks: str | None = None, ip_address: str | None = None) -> PlacementApplication:
        student = PlacementService._own_student(actor)
        offer = PlacementService._get_open_offer_for_student(actor, offer_id, student)
        if offer.status != JobOffer.STATUS_OPEN:
            raise ValidationFailed("This offer is not open for applications.", code="offer_not_open")
        now = timezone.now()
        if offer.application_deadline is not None and offer.application_deadline < now:
            raise ValidationFailed("The application deadline has passed.", code="deadline_passed")
        if not PlacementService.student_eligible(offer, student):
            raise PermissionDeniedError("You are not eligible for this offer.", code="not_eligible")

        app = active(PlacementApplication).filter(student=student, job_offer=offer).first()
        if app is None:
            app = PlacementApplication.objects.filter(student=student, job_offer=offer).first()
            if app is None:
                app = PlacementApplication(student=student, job_offer=offer)
            app.is_deleted = False
            app.deleted_at = None
        if app.status in (PlacementApplication.APPLIED, PlacementApplication.SHORTLISTED,
                          PlacementApplication.INTERVIEW_SCHEDULED, PlacementApplication.SELECTED,
                          PlacementApplication.OFFER_ACCEPTED):
            raise ConflictError("You have already applied to this offer.", code="already_applied")
        if app.status == PlacementApplication.REJECTED:
            raise ConflictError("You cannot re-apply to an offer you were rejected from.", code="already_applied")
        app.status = PlacementApplication.APPLIED
        app.applied_at = app.applied_at or now
        if remarks is not None:
            app.remarks = remarks
        app.updated_by = actor
        app.save()
        audit.record_audit(
            actor=actor, action=audit.CREATE, instance=app, model_name="PlacementApplication",
            changes={"status": PlacementApplication.APPLIED, "offer": str(offer.pk)}, ip_address=ip_address,
        )
        return app

    @staticmethod
    @transaction.atomic
    def withdraw(actor, offer_id, *, ip_address: str | None = None) -> PlacementApplication:
        student = PlacementService._own_student(actor)
        app = active(PlacementApplication).filter(student=student, job_offer_id=offer_id).first()
        if app is None:
            raise NotFoundError("No application found for this offer.", code="not_found")
        if app.status == PlacementApplication.WITHDRAWN:
            return app
        if app.status not in PlacementApplication.APPLIED_STATUSES and app.status != PlacementApplication.INTERESTED:
            raise ConflictError("This application cannot be withdrawn.", code="cannot_withdraw")
        app.status = PlacementApplication.WITHDRAWN
        app.updated_by = actor
        app.save()
        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=app, model_name="PlacementApplication",
            changes={"status": PlacementApplication.WITHDRAWN}, ip_address=ip_address,
        )
        return app

    # -------------------------------------------- placement profile edit

    @staticmethod
    @transaction.atomic
    def update_placement_profile(actor, data: dict[str, Any], *, student: StudentProfile | None = None,
                                 staff_edit: bool = False, ip_address: str | None = None) -> PlacementProfile:
        """Update a placement profile.

        Students update their own; staff/HR update any in-scope student
        (`staff_edit=True` re-validated against role + branch).
        """
        if student is None:
            student = PlacementService._own_student(actor)
            fields = STUDENT_EDITABLE_PLACEMENT_FIELDS
        else:
            assert_placement_manager(actor)
            PlacementService._assert_student_scope(actor, student)
            fields = STAFF_EDITABLE_PLACEMENT_FIELDS
            staff_edit = True

        profile = PlacementService.get_placement_profile(student, create=True)
        payload = {k: v for k, v in (data or {}).items() if k in fields}
        changes = audit.diff_fields(profile, payload)

        for key, value in payload.items():
            if key in ("resume_url", "portfolio_url", "linkedin_url"):
                value = PlacementService._clean_url_field(value)
            elif key in ("preferred_roles", "preferred_locations"):
                value = PlacementService._clean_str_list(value)
            elif key == "placed_package":
                value = PlacementService._clean_decimal(value, key)
            elif key == "is_placement_eligible":
                value = bool(value)
            elif key == "placement_status":
                value = str(value or "").strip().upper()
                valid = {c for c, _ in PlacementProfile.PLACEMENT_STATUS_CHOICES}
                if value not in valid:
                    raise ValidationFailed(
                        "Invalid placement status.",
                        field_errors={"placement_status": [f"Choose one of: {', '.join(sorted(valid))}."]},
                    )
                if not staff_edit and value not in STUDENT_SETTABLE_PLACEMENT_STATUSES:
                    raise PermissionDeniedError(
                        "Students cannot set this placement status.", code="role_not_permitted",
                    )
            elif key == "placed_at":
                if value in (None, ""):
                    value = None
                # datetimes pass through; ISO strings are parsed by DRF upstream
            setattr(profile, key, value)

        # placed_at is stamped when marked PLACED (manually or via SELECTED).
        if profile.placement_status == PlacementProfile.PLACED and profile.placed_at is None:
            profile.placed_at = timezone.now()

        profile.save()
        if changes:
            audit.record_audit(
                actor=actor, action=audit.UPDATE, instance=profile, model_name="PlacementProfile",
                changes=changes, ip_address=ip_address,
            )
        return profile

    @staticmethod
    @transaction.atomic
    def update_student_placement_status(actor, reg_no: str, data: dict[str, Any], *, ip_address: str | None = None) -> PlacementProfile:
        """HR/staff update a student's placement status + placed details."""
        student = PlacementService.get_student_for_actor(actor, reg_no, require_manager=True)
        allowed = {k: v for k, v in (data or {}).items() if k in STAFF_EDITABLE_PLACEMENT_FIELDS}
        return PlacementService.update_placement_profile(
            actor, allowed, student=student, staff_edit=True, ip_address=ip_address,
        )

    # --------------------------------------------------------- HR actions

    @staticmethod
    @transaction.atomic
    def create_offer(actor, data: dict[str, Any], *, ip_address: str | None = None) -> JobOffer:
        assert_placement_manager(actor)

        payload = dict(data)
        target_courses = payload.pop("target_courses", []) or []
        target_batches = payload.pop("target_batches", []) or []
        branch = payload.pop("branch", None)

        # Branch scope: non-global creators write into their own branch; HR can
        # never create institute-wide or other-branch offers.
        if not is_global(actor):
            own = _actor_branch_id(actor)
            if not own:
                raise PermissionDeniedError("Your account is not assigned to a branch.", code="no_branch_assigned")
            if branch is not None and str(getattr(branch, "pk", branch)) != str(own):
                raise PermissionDeniedError("You can only create offers for your own branch.", code="cross_branch_denied")
            branch = Branch.objects.filter(pk=own, is_deleted=False).first()
            if branch is None:
                raise PermissionDeniedError("Your branch is not configured.", code="no_branch_assigned")
        elif branch is not None and not isinstance(branch, Branch):
            branch = Branch.objects.filter(pk=branch, is_deleted=False).first()
            if branch is None:
                raise ValidationFailed("Branch not found.", field_errors={"branch": ["Unknown branch."]})

        company_name = (payload.get("company_name") or "").strip()
        job_title = (payload.get("job_title") or "").strip()
        if not company_name:
            raise ValidationFailed("company_name is required.", field_errors={"company_name": ["This field is required."]})
        if not job_title:
            raise ValidationFailed("job_title is required.", field_errors={"job_title": ["This field is required."]})

        job_type = (payload.get("job_type") or JobOffer.FULL_TIME).upper()
        if job_type not in {c for c, _ in JobOffer.JOB_TYPE_CHOICES}:
            raise ValidationFailed("Invalid job_type.", field_errors={"job_type": ["Choose FULL_TIME, INTERNSHIP or APPRENTICESHIP."]})
        work_mode = (payload.get("work_mode") or JobOffer.ONSITE).upper()
        if work_mode not in {c for c, _ in JobOffer.WORK_MODE_CHOICES}:
            raise ValidationFailed("Invalid work_mode.", field_errors={"work_mode": ["Choose ONSITE, HYBRID or REMOTE."]})
        status = (payload.get("status") or JobOffer.STATUS_DRAFT).upper()
        if status not in {c for c, _ in JobOffer.STATUS_CHOICES}:
            raise ValidationFailed("Invalid status.", field_errors={"status": ["Invalid status."]})

        if payload.get("min_attendance_pct") not in (None, ""):
            try:
                min_attendance = Decimal(str(payload["min_attendance_pct"]))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationFailed("min_attendance_pct must be a number.", field_errors={"min_attendance_pct": ["Enter a number 0-100."]})
            if min_attendance < 0 or min_attendance > 100:
                raise ValidationFailed("min_attendance_pct must be between 0 and 100.", field_errors={"min_attendance_pct": ["Enter a number 0-100."]})
        else:
            min_attendance = None

        offer = JobOffer.objects.create(
            company_name=company_name,
            job_title=job_title,
            job_type=job_type,
            location=(payload.get("location") or "").strip(),
            work_mode=work_mode,
            package_ctc=PlacementService._clean_decimal(payload.get("package_ctc"), "package_ctc"),
            stipend=PlacementService._clean_decimal(payload.get("stipend"), "stipend"),
            description=payload.get("description") or "",
            skills_required=PlacementService._clean_str_list(payload.get("skills_required")),
            application_deadline=payload.get("application_deadline"),
            drive_date=payload.get("drive_date"),
            external_apply_url=PlacementService._clean_url_field(payload.get("external_apply_url")),
            status=status,
            branch=branch,
            min_attendance_pct=min_attendance,
            notes=payload.get("notes") or None,
            created_by=actor if getattr(actor, "pk", None) else None,
        )

        courses = PlacementService._resolve_courses(target_courses, actor)
        batches = PlacementService._resolve_batches(target_batches, actor)
        if courses:
            offer.target_courses.set(courses)
        if batches:
            offer.target_batches.set(batches)

        audit.record_audit(
            actor=actor, action=audit.CREATE, instance=offer,
            changes={"company_name": company_name, "job_title": job_title, "status": status,
                     "branch": str(offer.branch_id) if offer.branch_id else None},
            ip_address=ip_address,
        )
        return offer

    @staticmethod
    def _resolve_courses(values, actor) -> list[Course]:
        ids = []
        for v in values or []:
            ids.append(str(getattr(v, "pk", v)))
        if not ids:
            return []
        return list(active(Course).filter(pk__in=ids))

    @staticmethod
    def _resolve_batches(values, actor) -> list[Batch]:
        ids = []
        for v in values or []:
            ids.append(str(getattr(v, "pk", v)))
        if not ids:
            return []
        batches = list(active(Batch).filter(pk__in=ids).select_related("branch"))
        for batch in batches:
            # Cross-branch targeting is refused.
            PlacementService.assert_batch_in_scope(actor, batch)
        return batches

    @staticmethod
    @transaction.atomic
    def update_offer(actor, offer: JobOffer, data: dict[str, Any], *, ip_address: str | None = None) -> JobOffer:
        assert_placement_manager(actor)
        PlacementService.assert_offer_in_scope(actor, offer)

        payload = dict(data)
        target_courses = payload.pop("target_courses", None)
        target_batches = payload.pop("target_batches", None)
        branch = payload.pop("branch", None)
        branch_provided = "branch" in data

        if not is_global(actor):
            # Branch pinning stays; cannot move an offer to another branch.
            payload.pop("branch", None)
            if branch_provided and branch is not None:
                requested = str(getattr(branch, "pk", branch))
                if offer.branch_id is not None and requested != str(offer.branch_id):
                    raise PermissionDeniedError("You cannot move an offer to another branch.", code="cross_branch_denied")
            branch_provided = False

        changes = audit.diff_fields(offer, payload)

        for key, value in payload.items():
            if key in ("company_name", "job_title", "location"):
                value = (value or "").strip()
            elif key == "job_type":
                value = str(value or "").upper()
                if value not in {c for c, _ in JobOffer.JOB_TYPE_CHOICES}:
                    raise ValidationFailed("Invalid job_type.", field_errors={"job_type": ["Invalid job type."]})
            elif key == "work_mode":
                value = str(value or "").upper()
                if value not in {c for c, _ in JobOffer.WORK_MODE_CHOICES}:
                    raise ValidationFailed("Invalid work_mode.", field_errors={"work_mode": ["Invalid work mode."]})
            elif key == "status":
                value = str(value or "").upper()
                if value not in {c for c, _ in JobOffer.STATUS_CHOICES}:
                    raise ValidationFailed("Invalid status.", field_errors={"status": ["Invalid status."]})
            elif key == "skills_required":
                value = PlacementService._clean_str_list(value)
            elif key in ("package_ctc", "stipend"):
                value = PlacementService._clean_decimal(value, key)
            elif key == "min_attendance_pct":
                if value in (None, ""):
                    value = None
                else:
                    try:
                        value = Decimal(str(value))
                    except (InvalidOperation, ValueError, TypeError):
                        raise ValidationFailed("min_attendance_pct must be a number.", field_errors={"min_attendance_pct": ["Enter a number 0-100."]})
                    if value < 0 or value > 100:
                        raise ValidationFailed("min_attendance_pct must be between 0 and 100.", field_errors={"min_attendance_pct": ["Enter a number 0-100."]})
            elif key == "external_apply_url":
                value = PlacementService._clean_url_field(value)
            setattr(offer, key, value)

        if branch_provided and is_global(actor):
            if branch in (None, ""):
                offer.branch = None
            else:
                branch_obj = Branch.objects.filter(pk=getattr(branch, "pk", branch), is_deleted=False).first()
                if branch_obj is None:
                    raise ValidationFailed("Branch not found.", field_errors={"branch": ["Unknown branch."]})
                offer.branch = branch_obj

        offer.save()

        if target_courses is not None:
            offer.target_courses.set(PlacementService._resolve_courses(target_courses, actor))
        if target_batches is not None:
            offer.target_batches.set(PlacementService._resolve_batches(target_batches, actor))

        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=offer, changes=changes, ip_address=ip_address,
        )
        return offer

    @staticmethod
    @transaction.atomic
    def set_offer_status(actor, offer: JobOffer, status: str, *, ip_address: str | None = None) -> JobOffer:
        assert_placement_manager(actor)
        PlacementService.assert_offer_in_scope(actor, offer)
        status = (status or "").upper()
        if status not in {c for c, _ in JobOffer.STATUS_CHOICES}:
            raise ValidationFailed("Invalid status.", field_errors={"status": ["Invalid status."]})
        old = offer.status
        offer.status = status
        offer.save(update_fields=["status"])
        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=offer,
            changes={"status": {"from": old, "to": status}}, ip_address=ip_address,
        )
        return offer

    @staticmethod
    @transaction.atomic
    def soft_delete_offer(actor, offer: JobOffer, *, ip_address: str | None = None) -> None:
        assert_placement_manager(actor)
        PlacementService.assert_offer_in_scope(actor, offer)
        offer.soft_delete()
        audit.record_audit(
            actor=actor, action=audit.DELETE, instance=offer,
            changes={"soft_delete": True, "company_name": offer.company_name}, ip_address=ip_address,
        )

    # ------------------------------------------------------- applicants

    @staticmethod
    def applicants(actor, offer: JobOffer, *, status: str | None = None, batch_id=None,
                   readiness: bool | None = None, search: str | None = None) -> QuerySet[PlacementApplication]:
        assert_placement_manager(actor)
        PlacementService.assert_offer_in_scope(actor, offer)
        qs = (
            active(PlacementApplication)
            .filter(job_offer=offer)
            .select_related("student", "student__user", "student__batch", "updated_by")
            .order_by("-applied_at", "-created_at")
        )
        if status:
            qs = qs.filter(status=status.upper())
        if batch_id:
            qs = qs.filter(
                Q(student__batch_id=batch_id)
                | Q(student__user__enrolments__batch_id=batch_id, student__user__enrolments__is_deleted=False)
            ).distinct()
        if readiness is not None:
            qs = qs.filter(student__placement_profile__is_placement_eligible=readiness)
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(student__reg_no__icontains=term)
                | Q(student__user__first_name__icontains=term)
                | Q(student__user__last_name__icontains=term)
                | Q(student__user__username__icontains=term)
                | Q(student__user__email__icontains=term)
            )
        return qs

    @staticmethod
    def get_application_for_actor(actor, application_id) -> PlacementApplication:
        app = active(PlacementApplication).filter(pk=application_id).select_related("job_offer", "student", "student__user").first()
        if app is None:
            raise NotFoundError("Placement application not found.", code="not_found")
        assert_placement_manager(actor)
        offer = app.job_offer
        PlacementService.assert_offer_in_scope(actor, offer)
        # Student scope: the application's student must be in the caller's branch.
        PlacementService._assert_student_scope(actor, app.student)
        return app

    @staticmethod
    @transaction.atomic
    def update_application_status(actor, application_id, data: dict[str, Any], *, ip_address: str | None = None) -> PlacementApplication:
        app = PlacementService.get_application_for_actor(actor, application_id)
        payload = dict(data or {})
        status = (payload.pop("status", None) or app.status).upper()
        if status not in HR_SETTABLE_APPLICATION_STATUSES:
            raise ValidationFailed(
                "Invalid application status.",
                field_errors={"status": [f"Choose one of: {', '.join(HR_SETTABLE_APPLICATION_STATUSES)}."]},
            )
        old = app.status
        app.status = status
        if payload.get("interview_date", None) is not None or "interview_date" in payload:
            app.interview_date = payload.get("interview_date")
        if "hr_notes" in payload:
            app.hr_notes = payload.get("hr_notes")
        if "remarks" in payload:
            app.remarks = payload.get("remarks")
        if "applied_at" in payload and payload["applied_at"] is not None:
            app.applied_at = payload["applied_at"]
        if app.status in (PlacementApplication.APPLIED, PlacementApplication.SHORTLISTED,
                          PlacementApplication.INTERVIEW_SCHEDULED, PlacementApplication.SELECTED,
                          PlacementApplication.OFFER_ACCEPTED) and app.applied_at is None:
            app.applied_at = timezone.now()
        app.updated_by = actor
        app.save()

        audit.record_audit(
            actor=actor, action=audit.UPDATE, instance=app, model_name="PlacementApplication",
            changes={"status": {"from": old, "to": app.status}}, ip_address=ip_address,
        )

        # Marking selected marks the student placed.
        if app.status in (PlacementApplication.SELECTED, PlacementApplication.OFFER_ACCEPTED):
            offer = app.job_offer
            profile = PlacementService.get_placement_profile(app.student, create=True)
            profile.placement_status = PlacementProfile.PLACED
            if not profile.placed_company:
                profile.placed_company = offer.company_name
            if not profile.placed_role:
                profile.placed_role = offer.job_title
            if profile.placed_package is None:
                profile.placed_package = offer.package_ctc if offer.package_ctc is not None else offer.stipend
            if profile.placed_at is None:
                profile.placed_at = timezone.now()
            profile.save()
            audit.record_audit(
                actor=actor, action=audit.UPDATE, instance=profile, model_name="PlacementProfile",
                changes={"placement_status": PlacementProfile.PLACED, "from_application": str(app.pk)},
                ip_address=ip_address,
            )
        # Interview scheduled implies an interviewing placement stage.
        elif app.status == PlacementApplication.INTERVIEW_SCHEDULED:
            profile = PlacementService.get_placement_profile(app.student, create=True)
            if profile.placement_status not in (PlacementProfile.PLACED,):
                profile.placement_status = PlacementProfile.INTERVIEWING
                profile.save(update_fields=["placement_status"])
        return app

    # ----------------------------------------------------- batch alerts

    @staticmethod
    @transaction.atomic
    def send_batch_alert(
        actor,
        *,
        batch_ids: list,
        title: str,
        message: str,
        channel: str = "IN_APP",
        target_audience: str = "STUDENTS",
        job_offer_id=None,
        template_key: str = "",
        template_parameters: dict | None = None,
        ip_address: str | None = None,
    ) -> PlacementAlert:
        """Fan a placement alert out to one or more batches + record history.

        Reuses `CommunicationService.send_batch_notification`, so per-batch
        recipient resolution, channel handling, WhatsApp templating and
        branch scoping are exactly the platform rules. HR sends only to batches
        in their own branch (Super Admin unscoped).
        """
        assert_placement_manager(actor)

        channel = (channel or "IN_APP").upper()
        target_audience = (target_audience or "STUDENTS").upper()
        if not title or not str(title).strip():
            raise ValidationFailed("Title is required.", field_errors={"title": ["This field is required."]})
        if not message or not str(message).strip():
            raise ValidationFailed("Message is required.", field_errors={"message": ["This field is required."]})

        clean_ids = [str(getattr(b, "pk", b)).strip() for b in (batch_ids or []) if str(getattr(b, "pk", b)).strip()]
        if not clean_ids:
            raise ValidationFailed("At least one batch is required.", field_errors={"batch_ids": ["Select one or more batches."]})

        batches = list(active(Batch).filter(pk__in=clean_ids).select_related("branch"))
        found = {str(b.pk) for b in batches}
        missing = [bid for bid in clean_ids if bid not in found]
        if missing:
            raise NotFoundError("One or more batches were not found.", code="batch_not_found")
        for batch in batches:
            PlacementService.assert_batch_in_scope(actor, batch)

        offer = None
        if job_offer_id:
            offer = active(JobOffer).filter(pk=job_offer_id).first()
            if offer is None:
                raise NotFoundError("Job offer not found.", code="job_offer_not_found")
            PlacementService.assert_offer_in_scope(actor, offer)

        from communications.services import CommunicationService

        dispatches = []
        campaign_ids = []
        total_recipients = 0
        for batch in batches:
            result = CommunicationService.send_batch_notification(
                actor=actor,
                batch_id=batch.pk,
                title=str(title).strip(),
                message=str(message).strip(),
                channel=channel,
                target_audience=target_audience,
                template_key=template_key or "",
                template_parameters=template_parameters or {},
            )
            recipient_count = int(result.get("recipient_count", 0) or 0)
            campaign_id = result.get("campaign_id")
            total_recipients += recipient_count
            if campaign_id:
                campaign_ids.append(str(campaign_id))
            dispatches.append({
                "batch_id": str(batch.pk),
                "batch_name": batch.name,
                "recipient_count": recipient_count,
                "campaign_id": str(campaign_id) if campaign_id else None,
                "sent_at": timezone.now().isoformat(),
            })

        alert = PlacementAlert.objects.create(
            job_offer=offer,
            title=str(title).strip(),
            message=str(message).strip(),
            channel=channel,
            target_audience=target_audience,
            dispatches=dispatches,
            campaign_ids=campaign_ids,
            recipient_count=total_recipients,
            sent_by=actor if getattr(actor, "pk", None) else None,
        )
        alert.batches.set(batches)

        audit.record_audit(
            actor=actor, action=audit.CREATE, instance=alert, model_name="PlacementAlert",
            changes={"title": alert.title, "batches": [str(b.pk) for b in batches],
                     "recipient_count": total_recipients, "offer": str(offer.pk) if offer else None},
            ip_address=ip_address,
        )
        return alert

    @staticmethod
    def alerts_for_actor(actor, *, job_offer_id=None) -> QuerySet[PlacementAlert]:
        assert_placement_manager(actor)
        qs = active(PlacementAlert).select_related("job_offer", "sent_by").prefetch_related("batches").order_by("-sent_at")
        if job_offer_id:
            qs = qs.filter(job_offer_id=job_offer_id)
        if is_global(actor):
            return qs
        own = _actor_branch_id(actor)
        if not own:
            return qs.none()
        # Alerts scoped to batches in the caller's branch (alerts without any
        # batch linkage are visible to managers in scope).
        return qs.filter(Q(batches__branch_id=own) | Q(batches__isnull=True)).distinct()

    # ------------------------------------------------- student directory

    @staticmethod
    def placement_students(actor, *, batch_id=None, placement_status=None, is_placement_eligible=None,
                           search=None, branch_id=None) -> list[StudentProfile]:
        """Branch-scoped student directory for placement management."""
        assert_placement_manager(actor)
        qs = (
            active(StudentProfile)
            .select_related("user", "user__branch", "batch", "batch__branch", "course")
            .order_by("reg_no")
        )
        if not is_global(actor):
            own = _actor_branch_id(actor)
            if own:
                qs = qs.filter(Q(user__branch_id=own) | Q(batch__branch_id=own, batch__is_deleted=False)).distinct()
            else:
                return []
        if batch_id:
            qs = qs.filter(Q(batch_id=batch_id) | Q(user__enrolments__batch_id=batch_id, user__enrolments__is_deleted=False)).distinct()
        if branch_id and is_global(actor):
            qs = qs.filter(Q(user__branch_id=branch_id) | Q(batch__branch_id=branch_id, batch__is_deleted=False)).distinct()
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(reg_no__icontains=term) | Q(user__first_name__icontains=term)
                | Q(user__last_name__icontains=term) | Q(user__username__icontains=term)
                | Q(user__email__icontains=term)
            )
        students = list(qs)
        if placement_status:
            wanted = placement_status.strip().upper()
            def _status(s):
                p = PlacementService.get_placement_profile(s, create=False)
                return p.placement_status if p else PlacementProfile.SEEKING
            students = [s for s in students if _status(s) == wanted]
        if is_placement_eligible is not None:
            def _eligible(s):
                p = PlacementService.get_placement_profile(s, create=False)
                return p.is_placement_eligible if p else True
            students = [s for s in students if _eligible(s) == is_placement_eligible]
        return students

    # ----------------------------------------------------- summaries

    @staticmethod
    def offer_summary(offer: JobOffer) -> dict:
        applications = active(PlacementApplication).filter(job_offer=offer)
        counts = applications.aggregate(
            total=Count("id"),
            applied=Count("id", filter=Q(status__in=PlacementApplication.APPLIED_STATUSES)),
            interviews=Count("id", filter=Q(status=PlacementApplication.INTERVIEW_SCHEDULED)),
            selected=Count("id", filter=Q(status__in=(PlacementApplication.SELECTED, PlacementApplication.OFFER_ACCEPTED))),
        )
        return {
            "applicants_count": counts["applied"] or 0,
            "interested_count": applications.filter(status=PlacementApplication.INTERESTED).count(),
            "interviews_scheduled_count": counts["interviews"] or 0,
            "selected_count": counts["selected"] or 0,
        }

    @staticmethod
    def placement_summary_for_student(student: StudentProfile, actor=None, offers=None) -> dict:
        """Structured placement summary for the Student Profile API."""
        profile = PlacementService.get_placement_profile(student, create=False)

        # Lazy import to avoid a cycle at module import time.
        from placements.serializers import JobOfferSerializer, PlacementApplicationSerializer

        # Applications: use the prefetch cache when available.
        try:
            raw_apps = list(student.placement_applications.all())
            applications = [a for a in raw_apps if not getattr(a, "is_deleted", False)]
        except Exception:
            applications = list(
                active(PlacementApplication).filter(student=student).select_related("job_offer", "job_offer__branch")
            )

        # Eligible offers: reuse the student's own scope. Managers viewing a
        # student get the same eligibility computation. Callers may inject a
        # pre-loaded offer list (directory views) to keep query counts bounded.
        if offers is not None:
            scoped = [o for o in offers if o.status == JobOffer.STATUS_OPEN and not o.is_deleted]
        else:
            scoped = list(PlacementService.scoped_offers(student.user).filter(status=JobOffer.STATUS_OPEN))
        eligible = [o for o in scoped if PlacementService.student_eligible(o, student)]
        interested = [a for a in applications if a.status == PlacementApplication.INTERESTED]
        applied = [a for a in applications if a.status in PlacementApplication.APPLIED_STATUSES]

        return {
            "placement_status": profile.placement_status if profile else PlacementProfile.SEEKING,
            "is_placement_eligible": profile.is_placement_eligible if profile else True,
            "resume_url": profile.resume_url if profile else None,
            "portfolio_url": profile.portfolio_url if profile else None,
            "linkedin_url": profile.linkedin_url if profile else None,
            "skills_summary": profile.skills_summary if profile else None,
            "preferred_roles": list(profile.preferred_roles) if profile else [],
            "preferred_locations": list(profile.preferred_locations) if profile else [],
            "placed_company": profile.placed_company if profile else None,
            "placed_role": profile.placed_role if profile else None,
            "placed_package": str(profile.placed_package) if profile and profile.placed_package is not None else None,
            "placed_at": profile.placed_at.isoformat() if profile and profile.placed_at else None,
            "eligible_offers": JobOfferSerializer(eligible, many=True, context={"applicant_counts": {}}).data,
            "interested_offers": JobOfferSerializer([a.job_offer for a in interested], many=True, context={"applicant_counts": {}}).data,
            "applied_offers": PlacementApplicationSerializer(applied, many=True, context={"applicant_counts": {}}).data,
            "eligible_offers_count": len(eligible),
            "interested_offers_count": len(interested),
            "applied_offers_count": len(applied),
        }
