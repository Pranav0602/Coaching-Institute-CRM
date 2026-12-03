"""
Course enrolment - the join between a student, a course and the cohort they sit in.

This is the record the rest of the system hangs off: fee invoices, attendance, exam results
and report cards all resolve through it. So the invariants are enforced here rather than in a
serializer, and they are enforced inside a transaction that also takes a row lock on the
batch, because seat capacity is a classic lost-update race - two receptionists enrolling the
41st student into a 40-seat batch at the same moment would both pass a naive count check.

Invariants:
  1. The batch must belong to the course being enrolled in.
  2. The student and the batch must be in the same branch.
  3. The student must actually hold the Student role.
  4. The batch must have a free seat.
  5. A student may hold only one live enrolment per course.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Q

from academics.models import Batch, CourseEnrolment
from academics.services.software_selection import normalize_and_validate_softwares
from accounts.models import Role, User
from institute_crm import audit
from institute_crm.exceptions import ConflictError, NotFoundError, ValidationFailed
from institute_crm.scoping import (
    assert_role,
    child_student_user_ids,
    narrow,
    scope_to_branch,
)
from institute_crm.utils import active

STATUS_ACTIVE = "ACTIVE"
STATUS_PENDING = "PENDING"
STATUS_COMPLETED = "COMPLETED"
STATUS_DROPPED = "DROPPED"

#: Statuses that occupy a live slot for a student + course (not history).
LIVE_STATUSES = (STATUS_ACTIVE, STATUS_PENDING)

#: Roles that may enrol or transfer students.
ENROLMENT_EDITORS = (
    Role.SUPER_ADMIN,
    Role.BRANCH_ADMIN,
    Role.RECEPTIONIST,
    Role.ADMISSION_COUNSELOR,
)

#: Only these transitions are allowed. An enrolment is never moved back to ACTIVE by this
#: API - re-admitting a student is a new enrolment, so the original record stays as history.
#: PENDING is a scheduled future enrolment; it activates when the cohort starts or is
#: explicitly activated, and it can be dropped before then.
_ALLOWED_TRANSITIONS = {
    STATUS_PENDING: {STATUS_ACTIVE, STATUS_DROPPED},
    STATUS_ACTIVE: {STATUS_COMPLETED, STATUS_DROPPED},
    STATUS_COMPLETED: set(),
    STATUS_DROPPED: set(),
}


class EnrolmentService:
    # ------------------------------------------------------------------ reads

    @staticmethod
    def visible_enrolments(actor: User):
        """Scoped through ``batch__branch``.

        The branch is taken from the batch, not the student: the batch is where the cohort
        physically runs and is the value validated on write, so it is the authoritative
        tenant anchor. A student record whose branch was later edited cannot move their
        enrolment out of the branch that is teaching them.
        """
        queryset = (
            active(CourseEnrolment)
            .select_related(
                "student", "student__student_profile", "course", "batch", "batch__branch"
            )
            .order_by("-enrolled_at", "student__first_name")
        )
        queryset = scope_to_branch(queryset, actor, branch_path="batch__branch")

        role = getattr(actor, "role_code", None)
        if role == Role.TEACHER:
            teacher_filter = (
                Q(batch__timetables__teacher_id=actor.pk, batch__timetables__is_deleted=False)
                | Q(batch__teachers=actor)
            )
            from academics.services.teacher_assignment_service import TeacherAssignmentService

            assigned_course_ids = list(
                TeacherAssignmentService.assigned_scope(actor)["course_ids"]
            )
            if assigned_course_ids:
                teacher_filter |= Q(batch__course_id__in=assigned_course_ids)
            queryset = queryset.filter(teacher_filter).distinct()
        elif role == Role.STUDENT:
            queryset = queryset.filter(student_id=actor.pk)
        elif role == Role.PARENT:
            queryset = queryset.filter(student_id__in=child_student_user_ids(actor))

        return queryset

    @staticmethod
    def filter_enrolments(
        actor: User,
        *,
        batch_id=None,
        course_id=None,
        student_id=None,
        status: str | None = None,
        search: str | None = None,
    ):
        queryset = narrow(
            EnrolmentService.visible_enrolments(actor),
            {
                "batch_id": batch_id,
                "course_id": course_id,
                "student_id": student_id,
                "status": status.upper() if status else None,
            },
        )
        if search:
            queryset = queryset.filter(
                Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__username__icontains=search)
                | Q(student__email__icontains=search)
                | Q(student__student_profile__reg_no__icontains=search)
            )
        return queryset

    @staticmethod
    def get_enrolment_for_actor(actor: User, enrolment_id) -> CourseEnrolment:
        try:
            return EnrolmentService.visible_enrolments(actor).get(pk=enrolment_id)
        except CourseEnrolment.DoesNotExist as exc:
            raise NotFoundError("Enrolment not found.") from exc

    @staticmethod
    def roster(actor: User, batch_id):
        """The active roster of one batch, ordered for a printable attendance sheet."""
        return (
            EnrolmentService.visible_enrolments(actor)
            .filter(batch_id=batch_id, status=STATUS_ACTIVE)
            .order_by("student__first_name", "student__last_name")
        )

    # ----------------------------------------------------------------- writes

    @staticmethod
    @transaction.atomic
    def enrol_student(
        *, actor: User, data: dict, ip_address: str | None = None
    ) -> CourseEnrolment:
        assert_role(
            actor,
            ENROLMENT_EDITORS,
            message="Only admissions and administrative staff can enrol students.",
        )

        student = data.get("student")
        batch = data.get("batch")
        course = data.get("course")

        if student is None or batch is None:
            raise ValidationFailed(
                "A student and a batch are both required to create an enrolment.",
                field_errors={
                    key: ["This field is required."]
                    for key, value in (("student", student), ("batch", batch))
                    if value is None
                },
            )

        # Lock the batch row for the rest of the transaction so the capacity check below
        # cannot be undercut by a concurrent enrolment.
        batch = Batch.objects.select_for_update().select_related("branch").get(pk=batch.pk)

        course = course or batch.course
        EnrolmentService._assert_batch_matches_course(batch, course)
        EnrolmentService._assert_student(student)
        EnrolmentService._assert_same_branch(student, batch)
        EnrolmentService._assert_actor_may_touch_batch(actor, batch)
        EnrolmentService._assert_no_live_enrolment(student, course)
        EnrolmentService._assert_capacity(batch)

        softwares = normalize_and_validate_softwares(
            course,
            data.get("softwares"),
            data.get("domains"),
        )

        try:
            enrolment = CourseEnrolment.objects.create(
                student=student,
                course=course,
                batch=batch,
                status=data.get("status") or EnrolmentService._default_status(batch),
                softwares=softwares,
            )
        except IntegrityError as exc:
            # partial unique constraint: one live enrolment per student + course.
            raise ConflictError(
                "This student has already been enrolled in that course.",
                code="duplicate_enrolment",
            ) from exc

        # Keep the denormalised pointer on the student profile in step, so batch-based
        # lookups elsewhere do not disagree with the enrolment table.
        EnrolmentService._sync_student_profile_batch(student, batch)

        audit.record_audit(
            actor=actor,
            action=audit.CREATE,
            instance=enrolment,
            changes={
                "student": str(student.pk),
                "course": str(course.pk),
                "batch": str(batch.pk),
                "softwares": list(enrolment.softwares or []),
            },
            ip_address=ip_address,
        )
        return enrolment

    @staticmethod
    @transaction.atomic
    def transfer_batch(
        *,
        actor: User,
        enrolment: CourseEnrolment,
        batch: Batch,
        ip_address: str | None = None,
    ) -> CourseEnrolment:
        """Move a live enrolment into a different cohort of the same course.

        **History-preserving.** The prior enrolment is *not* overwritten: it is
        closed (status ``DROPPED``, row retained) and a *new* enrolment record is
        opened in the target batch with the same live status. At most one live
        enrolment per student + course remains (enforced by a partial unique
        constraint), so there is never a conflicting active enrolment.
        """
        assert_role(
            actor,
            ENROLMENT_EDITORS,
            message="Only admissions and administrative staff can transfer students.",
        )
        if enrolment.status not in LIVE_STATUSES:
            raise ConflictError(
                "Only a live enrolment can be transferred.", code="enrolment_not_active"
            )
        if batch.pk == enrolment.batch_id:
            raise ConflictError(
                "The student is already in that batch.", code="same_batch"
            )

        student = enrolment.student
        course = enrolment.course
        previous_batch = enrolment.batch_id
        previous_status = enrolment.status
        previous_enrolment_id = enrolment.pk

        batch = Batch.objects.select_for_update().select_related("branch").get(pk=batch.pk)
        EnrolmentService._assert_batch_matches_course(batch, course)
        EnrolmentService._assert_batch_active(batch)
        EnrolmentService._assert_same_branch(student, batch)
        EnrolmentService._assert_actor_may_touch_batch(actor, batch)

        # Close the old record first (keep it as history), then open the new one.
        enrolment.status = STATUS_DROPPED
        enrolment.save(update_fields=["status"])

        EnrolmentService._assert_capacity(batch)

        try:
            new_enrolment = CourseEnrolment.objects.create(
                student=student,
                course=course,
                batch=batch,
                status=previous_status,
                softwares=list(enrolment.softwares or []),
            )
        except IntegrityError as exc:
            raise ConflictError(
                "This student has already been enrolled in that course.",
                code="duplicate_enrolment",
            ) from exc

        EnrolmentService._sync_student_profile_batch(student, batch)

        audit.record_audit(
            actor=actor,
            action=audit.UPDATE,
            instance=new_enrolment,
            changes={
                "batch": {"from": str(previous_batch), "to": str(batch.pk)},
                "transferred_from_enrolment": str(previous_enrolment_id),
                "previous_enrolment_closed": {"status": {"from": previous_status, "to": STATUS_DROPPED}},
            },
            ip_address=ip_address,
        )
        return new_enrolment

    @staticmethod
    @transaction.atomic
    def set_status(
        *,
        actor: User,
        enrolment: CourseEnrolment,
        status: str,
        ip_address: str | None = None,
    ) -> CourseEnrolment:
        assert_role(
            actor,
            ENROLMENT_EDITORS,
            message="Only admissions and administrative staff can change an enrolment status.",
        )

        target = (status or "").strip().upper()
        valid = {choice for choice, _ in CourseEnrolment.STATUS_CHOICES}
        if target not in valid:
            raise ValidationFailed(
                f"Unknown enrolment status '{status}'.",
                field_errors={"status": [f"Choose one of: {', '.join(sorted(valid))}."]},
            )
        if target == enrolment.status:
            return enrolment
        if target not in _ALLOWED_TRANSITIONS.get(enrolment.status, set()):
            raise ConflictError(
                f"An enrolment cannot move from {enrolment.status} to {target}.",
                code="invalid_status_transition",
            )

        previous = enrolment.status
        enrolment.status = target
        enrolment.save(update_fields=["status"])

        audit.record_audit(
            actor=actor,
            action=audit.UPDATE,
            instance=enrolment,
            changes={"status": {"from": previous, "to": target}},
            ip_address=ip_address,
        )
        return enrolment

    # --------------------------------------------- profile-level enrolment edit
    #: Roles allowed to correct an existing enrolment from the student profile
    #: (same set as profile editing). Students / parents / teachers are read-only.
    PROFILE_ENROLMENT_EDITORS = (
        Role.SUPER_ADMIN,
        Role.BRANCH_ADMIN,
        Role.RECEPTIONIST,
        Role.ADMISSION_COUNSELOR,
    )

    @staticmethod
    @transaction.atomic
    def edit_profile_enrolment(
        *,
        actor: User,
        enrolment: CourseEnrolment,
        batch=None,
        status: str | None = None,
        batch_provided: bool = False,
        status_provided: bool = False,
        softwares=None,
        softwares_provided: bool = False,
        domains=None,
        ip_address: str | None = None,
    ) -> CourseEnrolment:
        """Correct an existing enrolment's batch and/or status (profile staff).

        For authorized profile-editing staff only; branch scope enforced. Status
        may move among ACTIVE (ongoing) / PENDING / COMPLETED; DROPPED enrolments
        are not editable here and are never set (dropped/history lifecycle is
        unchanged). Client cannot touch computed group fields or write
        ``StudentProfile.batch`` directly. In one transaction:

        * target batch activity, course compatibility, student branch, capacity,
          and one-live-enrolment-per-student/course are validated;
        * a batch change preserves history (original row retained, closed as
          DROPPED; a new row opened in the target batch) - nothing is overwritten
          or hard-deleted;
        * ``StudentProfile.batch`` is re-synchronized with the selected
          ACTIVE/current enrolment; audit recorded.
        """
        assert_role(
            actor,
            EnrolmentService.PROFILE_ENROLMENT_EDITORS,
            message="Only authorized staff can edit enrolments.",
        )

        # Lock the enrolment row for the rest of the transaction.
        enrolment = (
            CourseEnrolment.objects.select_for_update()
            .select_related("student", "course", "batch", "batch__branch")
            .get(pk=enrolment.pk, is_deleted=False)
        )
        student = enrolment.student
        course = enrolment.course

        if enrolment.status == STATUS_DROPPED:
            raise ConflictError(
                "A dropped enrolment cannot be edited; create a new enrolment instead.",
                code="enrolment_dropped",
            )

        # Branch scope: actor + student + target batch (checked again below).
        from institute_crm.scoping import assert_same_branch

        assert_same_branch(
            actor, student.branch_id,
            message="You can only edit enrolments for students in your own branch.",
        )

        # ---- status
        current_status = enrolment.status
        new_status = current_status
        if status_provided:
            new_status = (status or "").strip().upper()
            if new_status == STATUS_DROPPED:
                raise ValidationFailed(
                    "Use the drop workflow to drop an enrolment; "
                    "here choose ACTIVE, PENDING or COMPLETED.",
                    field_errors={"status": ["Choose ACTIVE, PENDING or COMPLETED."]},
                )
            if new_status not in (STATUS_ACTIVE, STATUS_PENDING, STATUS_COMPLETED):
                raise ValidationFailed(
                    f"Unknown enrolment status '{status}'.",
                    field_errors={"status": ["Choose ACTIVE, PENDING or COMPLETED."]},
                )

        # ---- target batch
        target_batch = enrolment.batch
        if batch_provided and batch is not None and batch != "":
            if isinstance(batch, Batch):
                target_batch = batch
            else:
                target_batch = (
                    Batch.objects.filter(pk=batch, is_deleted=False)
                    .select_related("branch")
                    .first()
                )
            if target_batch is None:
                raise ValidationFailed(
                    "Batch not found.",
                    field_errors={"batch": ["Unknown or inactive batch."]},
                    code="batch_not_found",
                )
        elif batch_provided and (batch is None or batch == ""):
            raise ValidationFailed(
                "A batch is required.", field_errors={"batch": ["This field is required."]},
            )

        # Re-lock target batch for capacity.
        target_batch = Batch.objects.select_for_update().select_related("branch").get(pk=target_batch.pk)
        EnrolmentService._assert_batch_active(target_batch)
        EnrolmentService._assert_batch_matches_course(target_batch, course)
        EnrolmentService._assert_same_branch(student, target_batch)
        EnrolmentService._assert_actor_may_touch_batch(actor, target_batch)

        batch_changed = target_batch.pk != enrolment.batch_id

        # ---- one-live-enrolment-per-student/course (excluding self)
        if new_status in LIVE_STATUSES:
            conflicting = (
                active(CourseEnrolment)
                .filter(student=student, course=course, status__in=LIVE_STATUSES)
                .exclude(pk=enrolment.pk)
                .first()
            )
            if conflicting is not None:
                raise ConflictError(
                    f"{student.get_full_name() or student.username} already has a "
                    f"{conflicting.status.lower()} enrolment in this course.",
                    code="duplicate_enrolment",
                )

        # ---- capacity: counting live slots on target, excluding self
        if new_status in LIVE_STATUSES:
            taken = (
                active(CourseEnrolment)
                .filter(batch=target_batch, status__in=LIVE_STATUSES)
                .exclude(pk=enrolment.pk)
                .count()
            )
            # `taken` excludes self; self will occupy one live slot in target.
            if taken + 1 > target_batch.max_capacity:
                raise ConflictError(
                    f"Batch '{target_batch.name}' is full ({target_batch.max_capacity} seats).",
                    code="batch_full",
                )

        previous_batch_id = enrolment.batch_id
        previous_status = current_status
        existing_softwares = list(enrolment.softwares or [])

        # ---- softwares (validated against the course's checkbox rules)
        if softwares_provided:
            new_softwares = normalize_and_validate_softwares(course, softwares, domains)
        else:
            new_softwares = existing_softwares
        softwares_changed = list(new_softwares) != existing_softwares

        if not batch_changed:
            # ---- status-only change in place (history retained)
            enrolment.status = new_status
            fields = ["status"]
            if softwares_changed:
                enrolment.softwares = new_softwares
                fields.append("softwares")
            enrolment.save(update_fields=fields)
            result = enrolment
        else:
            # ---- batch correction: preserve history. Close original, open new.
            enrolment.status = STATUS_DROPPED
            enrolment.save(update_fields=["status"])
            try:
                result = CourseEnrolment.objects.create(
                    student=student,
                    course=course,
                    batch=target_batch,
                    status=new_status,
                    softwares=new_softwares,
                )
            except IntegrityError as exc:
                raise ConflictError(
                    "This student has already been enrolled in that course.",
                    code="duplicate_enrolment",
                ) from exc

        # ---- synchronize StudentProfile.batch with selected ACTIVE/current
        EnrolmentService._sync_profile_batch_after_edit(student)

        audit.record_audit(
            actor=actor,
            action=audit.UPDATE,
            instance=result,
            changes={
                "batch": {"from": str(previous_batch_id), "to": str(target_batch.pk)},
                "status": {"from": previous_status, "to": new_status},
                "softwares": {"from": existing_softwares, "to": list(new_softwares)},
                "transferred_from_enrolment": str(enrolment.pk) if batch_changed else None,
                "student": str(student.pk),
            },
            ip_address=ip_address,
        )
        return result

    @staticmethod
    def _sync_profile_batch_after_edit(student: User) -> None:
        """Re-sync ``StudentProfile.batch`` with the selected ACTIVE enrolment."""
        profile = getattr(student, "student_profile", None)
        if profile is None:
            return
        active_qs = (
            active(CourseEnrolment)
            .filter(student=student, status=STATUS_ACTIVE)
            .exclude(batch__is_deleted=True)
        )
        if not active_qs.exists():
            return
        # prefer keeping the current assignment when it is still ACTIVE
        chosen = active_qs.filter(batch_id=profile.batch_id).first()
        if chosen is None:
            chosen = active_qs.order_by("-enrolled_at", "-pk").first()
        if chosen is not None:
            # sync profile.batch + admission state via established service logic
            EnrolmentService._sync_student_profile_batch(student, chosen.batch)

    @staticmethod
    @transaction.atomic
    def update_enrolment(
        *, actor: User, enrolment: CourseEnrolment, data: dict, ip_address: str | None = None
    ) -> CourseEnrolment:
        """Generic update used by the viewset, routed to the specific rules above.

        Batch and status changes carry real business rules, so they are delegated rather
        than applied by ``setattr``. Anything else is rejected: there is no other field on
        an enrolment that is safe to edit in place.
        """
        payload = dict(data)
        payload.pop("student", None)  # re-pointing an enrolment at another student is never valid
        payload.pop("course", None)   # ditto - that is a new enrolment, not an edit

        batch = payload.pop("batch", None)
        status = payload.pop("status", None)
        softwares = payload.pop("softwares", None)
        raw_domains = payload.pop("domains", None)

        if batch is not None and batch.pk != enrolment.batch_id:
            enrolment = EnrolmentService.transfer_batch(
                actor=actor, enrolment=enrolment, batch=batch, ip_address=ip_address
            )
        if status is not None:
            enrolment = EnrolmentService.set_status(
                actor=actor, enrolment=enrolment, status=status, ip_address=ip_address
            )
        if softwares is not None:
            normalized = normalize_and_validate_softwares(
                enrolment.course, softwares, raw_domains
            )
            if normalized != list(enrolment.softwares or []):
                previous = list(enrolment.softwares or [])
                enrolment.softwares = normalized
                enrolment.save(update_fields=["softwares"])
                audit.record_audit(
                    actor=actor,
                    action=audit.UPDATE,
                    instance=enrolment,
                    changes={"softwares": {"from": previous, "to": normalized}},
                    ip_address=ip_address,
                )
        return enrolment

    @staticmethod
    @transaction.atomic
    def soft_delete_enrolment(
        *, actor: User, enrolment: CourseEnrolment, ip_address: str | None = None
    ) -> None:
        """Withdraw an enrolment.

        Prefer :meth:`set_status` with ``DROPPED`` - that keeps the record visible in
        reporting. This exists for correcting a mistaken entry, and is refused once the
        enrolment has attendance or results attached, because removing it would orphan them.
        """
        assert_role(
            actor,
            ENROLMENT_EDITORS,
            message="Only admissions and administrative staff can remove enrolments.",
        )

        from academics.models import Attendance

        marked = active(Attendance).filter(
            student_id=enrolment.student_id,
            lecture__timetable__batch_id=enrolment.batch_id,
        ).count()
        if marked:
            raise ConflictError(
                f"This enrolment already has {marked} attendance record(s). "
                "Mark it as DROPPED instead so the history is preserved.",
                code="enrolment_has_history",
            )

        enrolment.soft_delete()
        audit.record_audit(
            actor=actor,
            action=audit.DELETE,
            instance=enrolment,
            changes={
                "soft_delete": True,
                "student": str(enrolment.student_id),
                "course": str(enrolment.course_id),
            },
            ip_address=ip_address,
        )

    # -------------------------------------------------------------- internals

    @staticmethod
    def _assert_batch_matches_course(batch: Batch, course) -> None:
        if course is None:
            raise ValidationFailed(
                "A course is required.", field_errors={"course": ["This field is required."]}
            )
        if batch.course_id != course.pk:
            raise ValidationFailed(
                f"Batch '{batch.name}' does not run the selected course.",
                field_errors={"batch": ["Choose a batch that belongs to this course."]},
            )

    @staticmethod
    def _assert_student(student: User) -> None:
        if getattr(student, "is_deleted", False) or not student.is_active:
            raise ValidationFailed(
                "That student account is inactive.",
                field_errors={"student": ["Account is inactive."]},
            )
        profile = getattr(student, "student_profile", None)
        if profile is not None and getattr(profile, "admission_status", None) == "CANCELLED":
            raise ValidationFailed(
                "This student's admission is cancelled; reinstate admission before enrolling.",
                field_errors={"student": ["Admission is cancelled."]},
            )
        if student.role_code != Role.STUDENT:
            raise ValidationFailed(
                "Only accounts with the Student role can be enrolled in a course.",
                field_errors={"student": ["This account is not a student."]},
            )

    @staticmethod
    def _assert_same_branch(student: User, batch: Batch) -> None:
        if student.branch_id and student.branch_id != batch.branch_id:
            raise ValidationFailed(
                f"{student.get_full_name() or student.username} belongs to a different "
                "branch from this batch.",
                field_errors={"batch": ["Student and batch must be in the same branch."]},
            )

    @staticmethod
    def _assert_actor_may_touch_batch(actor: User, batch: Batch) -> None:
        from institute_crm.scoping import assert_same_branch

        assert_same_branch(
            actor,
            batch.branch_id,
            message="You can only enrol students into batches in your own branch.",
        )

    @staticmethod
    def _assert_no_live_enrolment(student: User, course) -> None:
        existing = (
            active(CourseEnrolment)
            .filter(student=student, course=course, status__in=LIVE_STATUSES)
            .first()
        )
        if existing:
            raise ConflictError(
                f"{student.get_full_name() or student.username} already has a "
                f"{existing.status.lower()} enrolment in this course.",
                code="duplicate_enrolment",
            )

    @staticmethod
    def _assert_capacity(batch: Batch) -> None:
        taken = active(CourseEnrolment).filter(batch=batch, status__in=LIVE_STATUSES).count()
        if taken >= batch.max_capacity:
            raise ConflictError(
                f"Batch '{batch.name}' is full ({batch.max_capacity} seats).",
                code="batch_full",
            )

    @staticmethod
    def _assert_batch_active(batch: Batch) -> None:
        if getattr(batch, "is_deleted", False):
            raise ValidationFailed(
                f"Batch '{batch.name}' is not active.",
                field_errors={"batch": ["Choose an active batch."]},
                code="batch_inactive",
            )

    @staticmethod
    def _default_status(batch: Batch) -> str:
        """Scheduled future enrolments start as PENDING; otherwise ACTIVE."""
        try:
            from django.utils import timezone
            if batch.start_date and batch.start_date > timezone.now().date():
                return STATUS_PENDING
        except Exception:
            pass
        return STATUS_ACTIVE

    @staticmethod
    def _sync_student_profile_batch(student: User, batch: Batch) -> None:
        """Best-effort update of ``StudentProfile.batch``; absent profile is not an error."""
        profile = getattr(student, "student_profile", None)
        if profile is None:
            return
        fields = []
        if profile.batch_id != batch.pk:
            profile.batch = batch
            fields.append("batch")
        if getattr(profile, "admission_status", None) != "ENROLLED":
            profile.admission_status = "ENROLLED"
            fields.append("admission_status")
        if fields:
            profile.save(update_fields=fields)
