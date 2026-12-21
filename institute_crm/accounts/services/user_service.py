"""
User lifecycle and self-service profile management.

Responsibilities: creating and updating users under branch-scoping rules, soft deletion,
profile detail edits, and profile photo upload/removal (local media, optionally mirrored
to S3).

Branch scoping rule
-------------------
A ``BRANCH_ADMIN`` may only see and administer users in their own branch, and any user
they create is forced into that branch regardless of what the request asked for. This is
enforced here rather than in the view so it holds for management commands and future
callers too.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from django.conf import settings
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone

from accounts.models import Branch, Role, User
from institute_crm import audit
from institute_crm.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationFailed,
)

logger = logging.getLogger("institute_crm.accounts")


USERNAME_MAX_LENGTH = 150
_UNICODE_USERNAME_VALIDATOR = UnicodeUsernameValidator()
_UNSUPPORTED_USERNAME_COMPONENT_RE = re.compile(r"[^\w.+-]+", re.UNICODE)
_REPEATED_UNDERSCORE_RE = re.compile(r"_+")
_WHITESPACE_RE = re.compile(r"\s+")

DEFAULT_USERNAME_MODE = "default"
CUSTOM_USERNAME_MODE = "custom"
USERNAME_MODES = (DEFAULT_USERNAME_MODE, CUSTOM_USERNAME_MODE)


def normalise_id_list(raw: Any) -> list[str]:
    """Flatten a multi-value id filter into clean string ids.

    Accepts a repeated query param (list), an axios ``name[]`` list, a
    comma-joined string, or commas inside list elements; strips whitespace and
    drops empties. Used only to *narrow* an already visibility-scoped queryset.
    """
    if raw in (None, "", [], ()):  # noqa: PLC1901 - explicit empty check
        return []
    items = raw if isinstance(raw, (list, tuple, set)) else [raw]
    ids: list[str] = []
    for item in items:
        if item is None:
            continue
        for part in str(item).split(","):
            part = part.strip()
            if part:
                ids.append(part)
    return ids


#: Fields a user may edit on their own profile. Deliberately excludes role, branch,
#: is_active and is_staff - privilege changes go through `UserService.update_user`,
#: which is permission-gated.
SELF_EDITABLE_FIELDS = ("first_name", "last_name", "email", "phone")

#: Magic bytes for the image formats we accept. Checked in addition to the file
#: extension, because an extension is attacker-controlled metadata.
_IMAGE_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"RIFF", "webp"),  # followed by 'WEBP' at offset 8
)


def _safe_username_component(value: Any, fallback: str) -> str:
    text = _WHITESPACE_RE.sub("_", str(value or "").strip())
    text = _UNSUPPORTED_USERNAME_COMPONENT_RE.sub("_", text)
    text = _REPEATED_UNDERSCORE_RE.sub("_", text).strip("_")
    return text or fallback


def _generate_student_username(*, first_name: str = "", last_name: str = "", reg_no: str) -> str:
    """Return a valid unique ``studentname@Regno`` username.

    Whitespace runs in ``studentname`` become ``_``. Any character Django's
    ``UnicodeUsernameValidator`` would reject in a component - including ``/``
    in registration numbers - is replaced with ``_``; repeated replacements are
    collapsed and leading/trailing replacement underscores are trimmed. The
    ``studentname`` portion is truncated so the full value fits 150 characters.
    On case-insensitive collisions a numeric suffix is appended to
    ``studentname`` before ``@`` (``name2@Regno``), preserving ``@Regno``.
    """
    raw_name = " ".join(part.strip() for part in (first_name or "", last_name or "") if part.strip())
    name_part = _safe_username_component(raw_name, "student")
    reg_part = _safe_username_component(reg_no, "Regno")

    max_reg_len = USERNAME_MAX_LENGTH - len("student") - 1
    if len(reg_part) > max_reg_len:
        reg_part = reg_part[:max_reg_len].strip("_") or "Regno"

    max_name_len = max(1, USERNAME_MAX_LENGTH - len(reg_part) - 1)
    name_part = name_part[:max_name_len].strip("_").rstrip("_") or "student"
    base_name = name_part
    candidate = f"{name_part}@{reg_part}"
    suffix_number = 2
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = str(suffix_number)
        suffix_number += 1
        available = max(1, max_name_len - len(suffix))
        stem = base_name[:available].strip("_").rstrip("_") or "student"
        candidate = f"{stem}{suffix}@{reg_part}"
    return candidate


def _validate_username(value: str) -> None:
    if len(value) > USERNAME_MAX_LENGTH:
        raise ValidationFailed(
            "Username is too long.",
            field_errors={"username": [f"Ensure this field has no more than {USERNAME_MAX_LENGTH} characters."]},
            code="username_too_long",
        )
    try:
        _UNICODE_USERNAME_VALIDATOR(value)
    except DjangoValidationError as exc:
        raise ValidationFailed(
            "Enter a valid username.",
            field_errors={"username": list(exc.messages)},
            code="invalid_username",
        ) from exc


class UserService:
    # ------------------------------------------------------------- retrieval

    @staticmethod
    def visible_users(actor: User) -> QuerySet[User]:
        """Base queryset an actor is permitted to see.

        Branch admins are confined to their own branch. Anyone without an
        administrative role sees only themselves.
        """
        base = User.objects.filter(is_deleted=False).select_related("role", "branch")

        if actor.is_superuser or actor.role_code == Role.SUPER_ADMIN:
            return base
        if actor.role_code in (Role.BRANCH_ADMIN, Role.ADMISSION_COUNSELOR):
            # A branch admin with no branch assigned is a data error; return nothing
            # rather than silently exposing every branch.
            if not actor.branch_id:
                return base.none()
            scope = base.filter(branch_id=actor.branch_id)
            if actor.role_code == Role.BRANCH_ADMIN:
                # Branch admins may also discover unassigned teachers so they can
                # assign them to their branch; they still can't see other branches.
                from django.db.models import Q
                scope = base.filter(
                    Q(branch_id=actor.branch_id)
                    | Q(role__code=Role.TEACHER, branch__isnull=True)
                )
            return scope
        if actor.role_code == Role.RECEPTIONIST:
            # The reception desk may see the student roster of its own campus, but not
            # arbitrary staff accounts. Fails closed without a branch.
            if not actor.branch_id:
                return base.none()
            return base.filter(branch_id=actor.branch_id, role__code=Role.STUDENT)
        if actor.role_code == Role.HR:
            # Human Resources has branch-scoped read access to the student roster
            # (courses and batches are catalogue/branch data readable through the
            # academics APIs); it never sees other branches' users. Fails closed
            # without a branch. Read-only: user administration stays admin-only.
            if not actor.branch_id:
                return base.none()
            return base.filter(branch_id=actor.branch_id, role__code=Role.STUDENT)
        return base.filter(pk=actor.pk)

    #: Staff roles surfaced by staff directories (no STUDENT/PARENT accounts).
    STAFF_ROLES = (
        Role.TEACHER, Role.ADMISSION_COUNSELOR, Role.ACCOUNTANT, Role.RECEPTIONIST,
        Role.BRANCH_ADMIN, Role.SUPER_ADMIN, Role.HR,
    )

    @staticmethod
    def filter_users(
        actor: User,
        *,
        role: str | None = None,
        roles: Any | None = None,
        staff_only: bool = False,
        branch_id: Any | None = None,
        branch_ids: Any | None = None,
        search: str | None = None,
        is_active: bool | None = None,
        name: str | None = None,
        email: str | None = None,
        reg_no: str | None = None,
        course_id: Any | None = None,
        batch_id: Any | None = None,
    ) -> QuerySet[User]:
        """Apply list filters on top of the actor's visibility scope."""
        from django.db.models import Q

        queryset = UserService.visible_users(actor)

        if role:
            queryset = queryset.filter(role__code=role)
        # Multi-role filtering: `roles=TEACHER,ADMISSION_COUNSELOR,...` or repeated
        # `roles` params. Only ever narrows.
        if roles:
            role_list = normalise_id_list(roles)
            if role_list:
                queryset = queryset.filter(role__code__in=role_list)
        # `staff_only=true`: exclude student/parent accounts; no full roster download.
        if staff_only:
            queryset = queryset.filter(role__code__in=UserService.STAFF_ROLES)
        # Branch narrowing. Only ever narrows; the visibility scope above already
        # bounds a non-global caller. Accepts a single value, repeated params, an
        # axios `branch_ids[]`, or comma-joined; blanks normalised out.
        # Teachers are also surfaced when assigned to the branch via
        # ``TeacherAssignment`` or ``Batch.teachers`` (not only ``User.branch``).
        requested_branch_ids: list[str] = []
        if branch_ids:
            requested_branch_ids = normalise_id_list(branch_ids)
        combined_branches = ([branch_id] if branch_id else []) + requested_branch_ids
        combined_branches = [str(b) for b in combined_branches if b]
        if combined_branches:
            queryset = queryset.filter(
                Q(branch_id__in=combined_branches)
                | Q(
                    role__code=Role.TEACHER,
                    teacher_assignments__branch_id__in=combined_branches,
                    teacher_assignments__is_deleted=False,
                )
                | Q(
                    role__code=Role.TEACHER,
                    assigned_batches__branch_id__in=combined_branches,
                    assigned_batches__is_deleted=False,
                )
            ).distinct()
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active)

        if search:
            term = search.strip()
            queryset = queryset.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
                | Q(username__icontains=term)
                | Q(email__icontains=term)
                | Q(phone__icontains=term)
            )
        if name:
            term = name.strip()
            queryset = queryset.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
                | Q(username__icontains=term)
            )
        if email:
            queryset = queryset.filter(email__icontains=email.strip())
        if reg_no:
            queryset = queryset.filter(student_profile__reg_no__icontains=reg_no.strip())
        if course_id:
            queryset = queryset.filter(
                Q(student_profile__course_id=course_id)
                | Q(student_profile__batch__course_id=course_id, student_profile__batch__is_deleted=False)
                | Q(enrolments__course_id=course_id, enrolments__is_deleted=False)
            ).distinct()
        if batch_id:
            queryset = queryset.filter(
                Q(student_profile__batch_id=batch_id)
                | Q(enrolments__batch_id=batch_id, enrolments__is_deleted=False)
            ).distinct()
        return queryset

    @staticmethod
    def get_user_for_actor(actor: User, user_id: Any) -> User:
        """Fetch one user within the actor's scope.

        Raises ``NotFoundError`` (not ``PermissionDeniedError``) for out-of-scope records
        so an ID cannot be probed for existence.
        """
        user = UserService.visible_users(actor).filter(pk=user_id).first()
        if user is None:
            raise NotFoundError("User not found.")
        return user

    # -------------------------------------------------------- create / update

    @staticmethod
    def _generate_username(*, first_name: str = "", last_name: str = "", email: str = "") -> str:
        """Build a unique, human-readable username for a direct onboarding.

        Preference order: the email local-part, then first/last name. A short numeric
        suffix is appended until the value is free, so two students called "Rahul"
        never collide.
        """
        candidates = []
        if email:
            candidates.append(email.split("@", 1)[0])
        joined = f"{first_name or ''}{last_name or ''}".strip()
        if joined:
            candidates.append(joined)

        base = next((c for c in candidates if c), "student")
        base = "".join(ch for ch in base.lower() if ch.isalnum()) or "student"
        base = base[:24]

        username = base
        suffix = 1
        while User.objects.filter(username__iexact=username).exists():
            suffix += 1
            username = f"{base}{suffix}"
        return username

    @staticmethod
    def _assert_phone_available(phone: str | None, *, exclude_pk=None) -> None:
        """Reject a phone number already held by a live account.

        The column is not unique at the database level (guardians share numbers), so the
        check is deliberately at the service boundary and only for direct onboarding.
        """
        if not phone:
            return
        queryset = User.objects.filter(is_deleted=False, phone=phone)
        if exclude_pk is not None:
            queryset = queryset.exclude(pk=exclude_pk)
        if queryset.exists():
            raise ConflictError(
                "That phone number is already registered to another account.",
                code="phone_taken",
                field_errors={"phone": ["This phone number is already in use."]},
            )

    @staticmethod
    @transaction.atomic
    def create_user(*, actor: User, data: dict[str, Any], ip_address: str | None = None) -> User:
        """Create a staff or student account.

        Administrators may create any role except that admin-role accounts
        (``SUPER_ADMIN`` / ``BRANCH_ADMIN``) may only be minted by a super admin.
        A receptionist may create student accounts only, and those are pinned to
        the receptionist's own branch. A branch admin's new users are likewise
        pinned to their own branch.
        """
        if not (actor.is_admin_role or actor.role_code == Role.RECEPTIONIST):
            raise PermissionDeniedError("Only administrators can create user accounts.")

        payload = dict(data)
        password = payload.pop("password", None)
        role = payload.get("role")

        if actor.role_code == Role.RECEPTIONIST:
            if not actor.branch_id:
                raise ValidationFailed(
                    "Your account is not assigned to a branch, so it cannot create students.",
                    code="actor_without_branch",
                )
            if role is not None and getattr(role, "code", role) != Role.STUDENT:
                raise PermissionDeniedError(
                    "The reception desk can only create student accounts.",
                    code="receptionist_student_only",
                )
            if role is None:
                role = Role.objects.filter(code=Role.STUDENT).first()
                if role is None:
                    raise ValidationFailed(
                        "The Student role is not configured.", code="student_role_missing"
                    )
            payload["role"] = role
            payload["branch"] = actor.branch

        # Admin-role accounts may only be minted by a super admin. Mirrors the
        # update_user guard (only a super admin may reassign role/branch): a
        # branch admin must not be able to create a peer BRANCH_ADMIN - or a
        # SUPER_ADMIN - in their branch via direct API calls.
        target_role_code = getattr(role, "code", role)
        if target_role_code in Role.ADMIN_ROLES and not (
            actor.is_superuser or actor.role_code == Role.SUPER_ADMIN
        ):
            raise PermissionDeniedError(
                "Only a super administrator can create administrator accounts.",
                code="admin_role_creation_forbidden",
            )

        if actor.role_code == Role.BRANCH_ADMIN:
            if not actor.branch_id:
                raise ValidationFailed(
                    "Your account is not assigned to a branch, so it cannot create users.",
                    code="actor_without_branch",
                )
            payload["branch"] = actor.branch

        username = (payload.get("username") or "").strip()
        if not username:
            username = UserService._generate_username(
                first_name=payload.get("first_name", ""),
                last_name=payload.get("last_name", ""),
                email=payload.get("email", ""),
            )
        _validate_username(username)
        if User.objects.filter(username__iexact=username).exists():
            raise ConflictError(
                f"The username '{username}' is already taken.",
                code="username_taken",
                field_errors={"username": ["This username is already taken."]},
            )
        payload["username"] = username

        UserService._assert_phone_available(payload.get("phone"))

        user = User(**payload)
        if password:
            from accounts.services.auth_service import AuthService

            AuthService.validate_password_strength(password, user=user)
            user.set_password(password)
            user.password_changed_at = timezone.now()
        else:
            # No usable password: the account is provisioned but must go through the
            # reset flow before first login.
            user.set_unusable_password()
        user.save()

        audit.record_audit(
            actor=actor,
            action=audit.CREATE,
            instance=user,
            changes={
                "username": user.username,
                "email": user.email,
                "role": user.role_code,
                "branch": str(user.branch_id) if user.branch_id else None,
            },
            ip_address=ip_address,
        )
        logger.info("User %s created by %s", user.username, actor.username)
        return user

    @staticmethod
    def create_student(
        *, actor: User, data: dict[str, Any], ip_address: str | None = None,
        send_welcome_email: bool = True,
    ) -> dict[str, Any]:
        """Direct student onboarding from the reception desk.

        Unlike lead conversion, this does not require a lead to move through the
        pipeline. It creates the student user, their profile (with guardian details) and,
        when a batch is supplied, a course enrolment. All branch/capacity invariants are
        delegated to :class:`EnrolmentService`.

        Admission itself is atomic: any validation/transaction failure rolls back the
        user, profile, enrolment, fee plan and audit rows. A strong server-generated
        temporary password is used (a caller may still pass an explicit ``password``);
        it is flagged ``must_change_password``, kept in memory only long enough to
        deliver, and NEVER returned, persisted in plaintext, or logged.

        Exactly one welcome email is sent AFTER the admission transaction commits,
        outside the DB transaction (``transaction.on_commit``); email failures are
        caught and reported via a truthful ``welcome_email`` status and never roll
        back the committed admission. Returns no plaintext credential.
        """
        from academics.services import EnrolmentService
        from users_profiles.models import StudentProfile

        if not (actor.is_admin_role or actor.role_code in (Role.RECEPTIONIST, Role.ADMISSION_COUNSELOR)):
            raise PermissionDeniedError("Only admissions and administrative staff can add students.")

        payload = dict(data)
        first_name = (payload.get("first_name") or "").strip()
        last_name = (payload.get("last_name") or "").strip()
        email = (payload.get("email") or "").strip()
        phone = (payload.get("phone") or "").strip() or None

        if not first_name:
            raise ValidationFailed(
                "A first name is required.",
                field_errors={"first_name": ["This field is required."]},
            )
        if not email:
            raise ValidationFailed(
                "An email address is required.",
                field_errors={"email": ["This field is required."]},
            )

        # A strong, server-generated temporary password by default. An explicit
        # caller-provided password is still honoured (validated for strength in
        # create_user); the preset UI value is removed. Held in memory only.
        supplied_password = payload.get("password") or None
        password = supplied_password or _generate_temporary_password()

        email_holder: dict[str, Any] = {}

        with transaction.atomic():
            if User.objects.filter(email__iexact=email, is_deleted=False).exists():
                raise ConflictError(
                    "A user with this email already exists.",
                    code="email_taken",
                    field_errors={"email": ["A user with this email already exists."]},
                )

            student_role = Role.objects.filter(code=Role.STUDENT).first()
            if student_role is None:
                raise ValidationFailed(
                    "The Student role is not configured.", code="student_role_missing"
                )

            branch = payload.get("branch")
            if actor.role_code in (Role.RECEPTIONIST, Role.ADMISSION_COUNSELOR):
                if not actor.branch_id:
                    raise ValidationFailed(
                        "Your account is not assigned to a branch, so it cannot add students.",
                        code="actor_without_branch",
                    )
                branch = actor.branch
            if branch is None:
                raise ValidationFailed(
                    "A branch is required.",
                    field_errors={"branch": ["This field is required."]},
                )

            course = payload.get("course")
            batch = payload.get("batch")
            if batch is not None:
                if course is not None and getattr(batch, "course_id", None) != getattr(course, "pk", None):
                    raise ValidationFailed(
                        "The selected batch does not run the selected course.",
                        field_errors={"batch": ["Choose a batch that belongs to this course."]},
                    )
                if getattr(batch, "branch_id", None) != getattr(branch, "pk", None):
                    raise ValidationFailed(
                        "The selected batch belongs to another branch.",
                        field_errors={"batch": ["Choose a batch in the selected branch."]},
                    )
                course = course or batch.course

            reg_no = (payload.get("reg_no") or "").strip()
            if not reg_no:
                import uuid as _uuid

                reg_no = (
                    f"ENR/{getattr(branch, 'code', 'BR')}/{timezone.now().year}/"
                    f"{_uuid.uuid4().hex[:5].upper()}"
                )
            if StudentProfile.objects.filter(reg_no__iexact=reg_no, is_deleted=False).exists():
                raise ConflictError(
                    "That registration number is already in use.",
                    code="reg_no_taken",
                    field_errors={"reg_no": ["This registration number is already in use."]},
                )

            username_mode = (payload.get("username_mode") or "").strip().lower()
            if username_mode not in USERNAME_MODES:
                username_mode = CUSTOM_USERNAME_MODE if (payload.get("username") or "").strip() else DEFAULT_USERNAME_MODE
            supplied_username = (payload.get("username") or "").strip()
            if username_mode == CUSTOM_USERNAME_MODE:
                if not supplied_username:
                    raise ValidationFailed(
                        "A custom username is required.",
                        field_errors={"username": ["Enter a username."]},
                        code="username_required",
                    )
                final_username = supplied_username
            elif username_mode == DEFAULT_USERNAME_MODE:
                final_username = ""
            else:
                final_username = supplied_username

            if not final_username:
                final_username = _generate_student_username(
                    first_name=first_name,
                    last_name=last_name,
                    reg_no=reg_no,
                )

            user = UserService.create_user(
                actor=actor,
                data={
                    "username": final_username,
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "phone": phone,
                    "role": student_role,
                    "branch": branch,
                    "password": password,
                },
                ip_address=ip_address,
            )

            # Require first-login password replacement. No plaintext is stored;
            # only this boolean flag is persisted.
            user.must_change_password = True
            user.save(update_fields=["must_change_password"])

            profile = StudentProfile.objects.create(
                user=user,
                reg_no=reg_no,
                dob=payload.get("dob") or None,
                gender=payload.get("gender") or "MALE",
                blood_group=payload.get("blood_group") or None,
                address=payload.get("address") or None,
                emergency_contact=payload.get("guardian_phone") or payload.get("emergency_contact") or None,
                secondary_phone=payload.get("secondary_phone") or None,
                guardian_name=payload.get("guardian_name") or None,
                guardian_phone=payload.get("guardian_phone") or None,
                guardian_relationship=payload.get("guardian_relationship") or None,
                course=course,
                batch=batch,
                college_name=(payload.get("college_name") or "").strip()[:200],
                agreed_fee=payload.get("agreed_fee") or 0,
                fee_notes=payload.get("fee_notes") or None,
            )

            # Installment plan at admission, atomic with admission. If schedule
            # validation fails, the whole transaction rolls back - no partially
            # admitted student. Supports duration-driven scheduling + down payment;
            # explicit `installments` rows remain supported for backwards compatibility.
            installment_plan = None
            raw_installments = payload.get("installments")
            num_installments = payload.get("num_installments")
            installment_duration = payload.get("installment_duration")
            try:
                down_payment_amount = Decimal(str(payload.get("down_payment") or 0))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationFailed(
                    "down_payment must be a number.", field_errors={"down_payment": ["Enter a valid amount."]},
                )
            first_payment_date = payload.get("first_payment_date")
            create_plan = (
                raw_installments is not None
                or num_installments
                or installment_duration
                or down_payment_amount > 0
            )
            if create_plan:
                from finance.models import StudentFeePlan
                from finance.services.finance_service import FinanceService

                agreed_fee = payload.get("agreed_fee") or 0
                # normalise simple {"due_date","amount"} rows when explicit rows given
                cleaned = None
                if raw_installments is not None:
                    cleaned = [
                        {"due_date": row.get("due_date"), "amount": row.get("amount")}
                        for row in raw_installments
                    ]
                # course tenure for automatic installment count when not specified
                duration_months = None
                if course is not None:
                    duration_months = getattr(course, "duration_months", None)
                installment_plan = FinanceService.create_fee_plan(
                    actor=actor,
                    student_user=user,
                    agreed_fee=agreed_fee,
                    installments=cleaned,
                    num_installments=num_installments,
                    source=StudentFeePlan.SOURCE_ADMISSION,
                    installment_duration=installment_duration,
                    down_payment=down_payment_amount,
                    down_payment_mode=payload.get("down_payment_mode") or "CASH",
                    down_payment_reference=payload.get("down_payment_reference"),
                    first_payment_date=first_payment_date,
                    duration_months=duration_months,
                )

            enrolment = None
            if batch is not None:
                enrolment = EnrolmentService.enrol_student(
                    actor=actor,
                    data={
                        "student": user,
                        "course": course,
                        "batch": batch,
                        "softwares": payload.get("softwares") or [],
                        "domains": payload.get("domains") or None,
                    },
                    ip_address=ip_address,
                )

            audit.record_audit(
                actor=actor,
                action=audit.CREATE,
                instance=profile,
                model_name="StudentProfile",
                changes={
                    "student": str(user.pk),
                    "reg_no": reg_no,
                    "branch": str(branch.pk),
                    "course": str(course.pk) if course else None,
                    "batch": str(batch.pk) if batch else None,
                },
                ip_address=ip_address,
            )

            email_holder.update(
                reg_no=reg_no,
                username=user.username,
                student_name=(user.get_full_name() or user.username),
                student_email=email,
            )

        result = {
            "user": user,
            "profile": profile,
            "enrolment": enrolment,
            "installment_plan": installment_plan,
        }

        # --- welcome email AFTER commit, OUTSIDE the DB transaction ----------
        if send_welcome_email:
            from accounts.services.welcome_email import (
                WelcomeEmailStatus, STATUS_SCHEDULED, STATUS_FAILED, WelcomeEmailService,
                ACCOUNT_RECOVERY_HINT,
            )

            def _deliver_welcome() -> None:
                # Network call happens on_commit, after the admission is durable;
                # never inside the transaction. `send_admission_welcome` never
                # raises; this extra guard guarantees email can never undo or
                # 500 an already-committed admission, and leaks no secrets.
                try:
                    email_holder["welcome_email"] = WelcomeEmailService.send_admission_welcome(
                        student_name=email_holder["student_name"],
                        reg_no=email_holder["reg_no"],
                        username=email_holder["username"],
                        temporary_password=password,
                        student_email=email_holder["student_email"],
                    )
                except Exception:  # noqa: BLE001 - delivery boundary
                    logger.warning("welcome_email delivery failed (sanitized)", exc_info=False)
                    email_holder["welcome_email"] = WelcomeEmailStatus(
                        status=STATUS_FAILED,
                        reason="Welcome email could not be sent.",
                        follow_up=ACCOUNT_RECOVERY_HINT,
                    )

            if transaction.get_connection().in_atomic_block:
                # An outer (caller/request-wide) transaction is still open: defer
                # until it commits; cannot report a synchronous final result.
                transaction.on_commit(_deliver_welcome)
                result["welcome_email"] = WelcomeEmailStatus(
                    status=STATUS_SCHEDULED,
                    reason="Welcome email will be sent once the admission commits.",
                ).as_dict()
            else:
                # Our inner atomic block already committed; deliver now, outside
                # any transaction. Failures are swallowed inside.
                # `transaction.on_commit` with no active atomic runs immediately.
                transaction.on_commit(_deliver_welcome)
                welcome = email_holder.get("welcome_email")
                result["welcome_email"] = (
                    welcome.as_dict() if isinstance(welcome, WelcomeEmailStatus)
                    else WelcomeEmailStatus(status=STATUS_SCHEDULED).as_dict()
                )

        return result

    @staticmethod
    @transaction.atomic
    def update_user(
        *,
        actor: User,
        user: User,
        data: dict[str, Any],
        ip_address: str | None = None,
    ) -> User:
        """Administrative update of another user (or oneself).

        The reception desk may correct contact details on a student in its own branch;
        it cannot touch staff accounts, roles, branches or activation flags.
        """
        is_self = actor.pk == user.pk
        is_reception_edit = (
            actor.role_code == Role.RECEPTIONIST
            and not is_self
            and user.role_code == Role.STUDENT
            and actor.branch_id
            and user.branch_id == actor.branch_id
        )
        if not (is_self or actor.is_admin_role or is_reception_edit):
            raise PermissionDeniedError("You can only edit your own profile.")

        payload = dict(data)
        password = payload.pop("password", None)

        if is_reception_edit:
            # Contact details only - no role, branch, password or status changes.
            allowed = set(SELF_EDITABLE_FIELDS)
            payload = {key: value for key, value in payload.items() if key in allowed}
            password = None

        # Privilege escalation guard: only a super admin may reassign role or branch.
        if not (actor.is_superuser or actor.role_code == Role.SUPER_ADMIN):
            for protected in ("role", "branch", "is_superuser", "is_staff"):
                payload.pop(protected, None)

        email = payload.get("email")
        if email and User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            raise ConflictError(
                "That email address is already in use by another account.",
                code="email_taken",
                field_errors={"email": ["This email address is already in use."]},
            )
        if "phone" in payload:
            UserService._assert_phone_available(payload.get("phone"), exclude_pk=user.pk)

        changes = audit.diff_fields(user, payload)

        for field, value in payload.items():
            setattr(user, field, value)

        if password:
            from accounts.services.auth_service import AuthService

            AuthService.validate_password_strength(password, user=user)
            user.set_password(password)
            user.password_changed_at = timezone.now()
            changes["password"] = {"from": "***", "to": "***"}

        user.save()

        if changes:
            audit.record_audit(
                actor=actor,
                action=audit.UPDATE,
                instance=user,
                changes=changes,
                ip_address=ip_address,
            )
        return user

    @staticmethod
    @transaction.atomic
    def soft_delete_user(*, actor: User, user: User, ip_address: str | None = None) -> User:
        """Deactivate and hide a user, retaining the row for audit and history."""
        if not actor.is_admin_role:
            raise PermissionDeniedError("Only administrators can remove user accounts.")
        if actor.pk == user.pk:
            raise ConflictError(
                "You cannot delete your own account.", code="cannot_delete_self"
            )

        user.is_deleted = True
        user.is_active = False
        user.save(update_fields=["is_deleted", "is_active", "version"])

        audit.record_audit(
            actor=actor,
            action=audit.DELETE,
            instance=user,
            changes={"soft_delete": True, "username": user.username},
            ip_address=ip_address,
        )
        logger.info("User %s soft-deleted by %s", user.username, actor.username)
        return user

    # ------------------------------------------------------ self-service profile

    @staticmethod
    @transaction.atomic
    def update_profile(
        *,
        user: User,
        data: dict[str, Any] | None = None,
        photo: UploadedFile | None = None,
        ip_address: str | None = None,
    ) -> User:
        """Update the signed-in user's own details, and optionally their photo.

        Only :data:`SELF_EDITABLE_FIELDS` are applied; anything else in ``data`` is
        ignored rather than rejected, so a client sending a full user object cannot
        accidentally escalate its own role.
        """
        payload = {
            field: value
            for field, value in (data or {}).items()
            if field in SELF_EDITABLE_FIELDS
        }

        email = payload.get("email")
        if email and User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            raise ConflictError(
                "That email address is already in use by another account.",
                code="email_taken",
                field_errors={"email": ["This email address is already in use."]},
            )

        changes = audit.diff_fields(user, payload)
        for field, value in payload.items():
            setattr(user, field, value)

        if payload:
            user.save()

        if photo is not None:
            UserService.set_profile_photo(user=user, photo=photo, ip_address=ip_address)
            changes["profile_photo"] = {"from": "previous", "to": "updated"}

        if changes:
            audit.record_audit(
                actor=user,
                action=audit.UPDATE,
                instance=user,
                model_name="UserProfile",
                changes=changes,
                ip_address=ip_address,
            )
        return user

    @staticmethod
    @transaction.atomic
    def set_profile_photo(
        *, user: User, photo: UploadedFile, ip_address: str | None = None
    ) -> User:
        """Validate and store a new avatar, replacing any existing one.

        Local media is authoritative. When ``USE_S3_FOR_UPLOADS`` is on the file is also
        mirrored to S3 and the object URL recorded in ``profile_picture``, so the avatar
        keeps resolving if the app server's disk is ephemeral.
        """
        UserService._validate_image(photo)

        old_file = user.profile_photo.name if user.profile_photo else None

        user.profile_photo = photo
        user.save(update_fields=["profile_photo", "version"])

        # Remove the superseded file only after the new one is committed, so a failure
        # never leaves the user without an avatar.
        if old_file:
            UserService._delete_stored_file(user, old_file)

        mirrored_url = UserService._mirror_to_s3(user)
        if mirrored_url:
            user.profile_picture = mirrored_url
            user.save(update_fields=["profile_picture", "version"])

        audit.record_audit(
            actor=user,
            action=audit.UPDATE,
            instance=user,
            model_name="UserProfilePhoto",
            changes={"filename": photo.name, "size_bytes": photo.size},
            ip_address=ip_address,
        )
        logger.info("Profile photo updated for %s", user.username)
        return user

    @staticmethod
    @transaction.atomic
    def remove_profile_photo(*, user: User, ip_address: str | None = None) -> User:
        """Clear the avatar, deleting the stored file and any mirrored URL."""
        if not user.profile_photo and not user.profile_picture:
            raise ConflictError(
                "There is no profile photo to remove.", code="no_profile_photo"
            )

        stored = user.profile_photo.name if user.profile_photo else None

        user.profile_photo = None
        user.profile_picture = None
        user.save(update_fields=["profile_photo", "profile_picture", "version"])

        if stored:
            UserService._delete_stored_file(user, stored)

        audit.record_audit(
            actor=user,
            action=audit.UPDATE,
            instance=user,
            model_name="UserProfilePhoto",
            changes={"removed": True},
            ip_address=ip_address,
        )
        return user

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _validate_image(photo: UploadedFile) -> None:
        """Reject oversized files, disallowed extensions and content/extension mismatch."""
        max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024)
        if photo.size and photo.size > max_bytes:
            raise ValidationFailed(
                f"The image is too large. Maximum size is {max_bytes // (1024 * 1024)} MB.",
                code="file_too_large",
                field_errors={"photo": ["Please choose a smaller image."]},
            )
        if not photo.size:
            raise ValidationFailed(
                "The uploaded file is empty.",
                code="empty_file",
                field_errors={"photo": ["The uploaded file is empty."]},
            )

        allowed: Iterable[str] = getattr(
            settings, "ALLOWED_IMAGE_EXTENSIONS", ("jpg", "jpeg", "png", "webp")
        )
        extension = Path(photo.name or "").suffix.lower().lstrip(".")
        if extension not in {ext.lower() for ext in allowed}:
            raise ValidationFailed(
                f"Unsupported image type '.{extension or 'unknown'}'. "
                f"Allowed types: {', '.join(allowed)}.",
                code="unsupported_image_type",
                field_errors={"photo": [f"Allowed types: {', '.join(allowed)}."]},
            )

        # Content sniffing: an extension alone is not evidence of file type.
        try:
            photo.seek(0)
            header = photo.read(12)
            photo.seek(0)
        except Exception:
            header = b""

        if header and not any(header.startswith(sig) for sig, _ in _IMAGE_SIGNATURES):
            raise ValidationFailed(
                "That file does not appear to be a valid image.",
                code="invalid_image_content",
                field_errors={"photo": ["Please upload a valid JPEG, PNG or WebP image."]},
            )

    @staticmethod
    def _delete_stored_file(user: User, name: str) -> None:
        """Delete a superseded media file. Never fatal - an orphan is preferable to a 500."""
        try:
            user.profile_photo.storage.delete(name)
        except Exception as exc:
            logger.warning("Could not delete old profile photo %s: %s", name, exc)

    @staticmethod
    def _mirror_to_s3(user: User) -> str | None:
        """Copy the stored avatar to S3 when configured. Returns the object URL, or None."""
        if not getattr(settings, "USE_S3_FOR_UPLOADS", False):
            return None
        if not user.profile_photo:
            return None
        try:
            from aws_services.s3_service import s3_service

            uploader = getattr(s3_service, "upload_fileobj", None)
            if not callable(uploader):
                return None
            user.profile_photo.open("rb")
            try:
                return uploader(
                    fileobj=user.profile_photo.file,
                    key=user.profile_photo.name,
                    content_type=None,
                )
            finally:
                user.profile_photo.close()
        except Exception as exc:
            # Local media still serves the avatar, so this is a warning, not an error.
            logger.warning("Could not mirror profile photo to S3 for %s: %s", user.username, exc)
            return None

    # -------------------------------------------------------------- summaries

    @staticmethod
    def role_distribution(actor: User) -> list[dict[str, Any]]:
        """Counts of active users per role, within the actor's visibility scope."""
        from django.db.models import Count

        rows = (
            UserService.visible_users(actor)
            .values("role__code", "role__name")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        return [
            {
                "role_code": row["role__code"] or "UNASSIGNED",
                "role_name": row["role__name"] or "Unassigned",
                "count": row["count"],
            }
            for row in rows
        ]


def resolve_branch(branch_id: Any) -> Branch:
    """Fetch an active branch or raise a domain error. Shared by several services."""
    branch = Branch.objects.filter(pk=branch_id, is_deleted=False).first()
    if branch is None:
        raise NotFoundError("Branch not found.", code="branch_not_found")
    return branch


def _generate_temporary_password() -> str:
    """Cryptographically strong, single-use temporary password (>=16 chars).

    Delegates to ``AuthService.generate_temporary_password`` so policy lives in
    one place; imported lazily to avoid a circular import at module load.
    """
    from accounts.services.auth_service import AuthService

    return AuthService.generate_temporary_password(16)

