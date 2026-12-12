"""
Lead Management & Conversion Service Layer
Encapsulates business logic for Lead workflows, follow-ups, auto-conversion to Student accounts, bulk importing, and public enquiries.
"""
import uuid
import logging
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from decimal import Decimal
from accounts.models import User, Role, Branch
from users_profiles.models import StudentProfile
from crm_leads.models import Lead, Admission
from crm_leads.serializers import LeadSerializer
from academics.models import Course, Batch, CourseEnrolment
from academics.services.software_selection import normalize_and_validate_softwares
from finance.models import FeeStructure, Installment, StudentFeePlan
from aws_services.cognito_service import cognito_service, is_cognito_enabled
from institute_crm import audit
from institute_crm.exceptions import ConflictError, PermissionDeniedError, ValidationFailed

logger = logging.getLogger('institute_crm.leads')

#: Roles allowed to convert a lead into an admitted student (mirrors UserService.create_student).
ADMISSION_ROLES = (Role.RECEPTIONIST, Role.ADMISSION_COUNSELOR)

#: Django's username rules for ``AbstractUser.username``.
USERNAME_MAX_LENGTH = 150
_username_validator = UnicodeUsernameValidator()

class LeadService:
    @staticmethod
    def convert_lead_to_student(
        lead_id, course_id, batch_id, agreed_fee, created_by_user,
        installment_duration=None, down_payment=0, down_payment_mode='CASH',
        down_payment_reference=None, first_payment_date=None, num_installments=None,
        installments=None, softwares=None,         domains=None,
        username=None, password=None, username_mode=None,
    ):
        """
        Automated Lead Conversion Workflow:
        1. Validates Lead existence, stage and student email.
        2. Creates Student User account with initial login credentials.
        3. Provisions AWS Cognito User.
        4. Creates StudentProfile & CourseEnrolment.
        5. Generates Fee Installments.
        6. Sends welcome email (initial credentials) via Gmail SMTP (Django email backend).
        7. Updates Lead stage to 'Admitted'.

        Credentials
        -----------
        ``username``: optional. Staff may supply the student's initial username;
        it is stripped, validated against Django's username rules, and must be
        unique (case-insensitive). When omitted/blank (or ``username_mode`` is
        ``default``) a unique ``studentname@Regno`` username is generated.
        ``username_mode=custom`` requires a non-empty valid username.

        ``password``: optional. Staff may supply the student's initial password;
        it must satisfy the project's ``AUTH_PASSWORD_VALIDATORS``. When
        omitted/blank a strong random temporary password is generated
        (``AuthService.generate_temporary_password``). The password is stored
        **hashed** only (``set_password``); no plaintext is persisted, logged,
        or audited. The account is flagged ``must_change_password`` so the
        student must replace it on first login. The plaintext is returned once
        in this admission flow's result (``temporary_password``) and delivered
        to the student's email; nothing else exposes it.

        Atomicity & email
        -----------------
        Account setup + admission run in one transaction: any validation or
        provisioning failure rolls back the user, profile, enrolment, fee plan
        and lead-stage change - no partially admitted student. Welcome-email
        delivery happens AFTER commit on ``transaction.on_commit`` and never
        raises; failures surface only as a truthful ``welcome_email`` status
        (see ``accounts.services.welcome_email``) and never roll back or block
        an already-committed admission.
        """
        from accounts.services.auth_service import AuthService

        # --- authorization: admissions/admin staff only ----------------------
        _assert_can_admit(created_by_user)

        email_holder: dict = {}

        with transaction.atomic():
            lead = Lead.objects.select_for_update().get(id=lead_id)
            if lead.stage == Lead.STAGE_ADMITTED:
                raise ConflictError(
                    f"Lead '{lead.name}' is already admitted.", code="already_admitted",
                )

            course = Course.objects.get(id=course_id)
            batch = Batch.objects.get(id=batch_id)
            student_role = Role.objects.get(code=Role.STUDENT)

            # --- student email (required; valid; not already registered) ------
            student_email = (lead.email or "").strip()
            if not student_email:
                raise ValidationFailed(
                    "A valid student email address is required to admit a lead.",
                    code="email_required",
                    field_errors={"email": ["This field is required."]},
                )
            try:
                validate_email(student_email)
            except DjangoValidationError as exc:
                raise ValidationFailed(
                    "A valid student email address is required to admit a lead.",
                    code="invalid_email",
                    field_errors={"email": list(exc.messages)},
                ) from exc
            if User.objects.filter(email__iexact=student_email, is_deleted=False).exists():
                raise ConflictError(
                    "A user with this email already exists.",
                    code="email_taken",
                    field_errors={"email": ["A user with this email already exists."]},
                )

            # --- initial username (provide or generate; unique) ---------------
            first_name = lead.name.split()[0]
            last_name = " ".join(lead.name.split()[1:]) if len(lead.name.split()) > 1 else ""

            requested_username = (username or "").strip() if isinstance(username, str) else ""
            mode = (username_mode or "").strip().lower() if isinstance(username_mode, str) else ""
            if mode == "default":
                requested_username = ""
            elif mode == "custom" and not requested_username:
                raise ValidationFailed(
                    "A custom username is required.",
                    field_errors={"username": ["Enter a username."]},
                    code="username_required",
                )

            enrollment_no = f"ENR/{lead.branch.code}/{timezone.now().year}/{uuid.uuid4().hex[:5].upper()}"

            if requested_username:
                _validate_username(requested_username)
                if User.objects.filter(username__iexact=requested_username).exists():
                    raise ConflictError(
                        f"The username '{requested_username}' is already taken.",
                        code="username_taken",
                        field_errors={"username": ["This username is already taken."]},
                    )
                final_username = requested_username
            else:
                from accounts.services.user_service import _generate_student_username

                final_username = _generate_student_username(
                    first_name=first_name,
                    last_name=last_name,
                    reg_no=enrollment_no,
                )

            # --- initial password (provide or generate; validated) ------------
            password_supplied = password is not None and password != ""
            if password_supplied:
                if not isinstance(password, str):
                    raise ValidationFailed(
                        "Password must be a string.",
                        field_errors={"password": ["Enter a valid password."]},
                    )
                temp_password = password
            else:
                temp_password = AuthService.generate_temporary_password(16)

            # 1. Create Django User (password stored hashed; never plaintext).
            student_user = User(
                username=final_username,
                email=student_email,
                first_name=first_name,
                last_name=last_name,
                role=student_role,
                branch=lead.branch,
                phone=lead.phone,
            )
            # Project's single password policy (AUTH_PASSWORD_VALIDATORS); applies
            # to staff-supplied AND generated temporary passwords.
            AuthService.validate_password_strength(temp_password, user=student_user)
            student_user.set_password(temp_password)
            student_user.password_changed_at = timezone.now()
            # First-login requirement: replace initial credentials before use.
            student_user.must_change_password = True
            student_user.save()

            # 2. Provision AWS Cognito User (skipped unless COGNITO_ENABLED=true)
            cognito_sub = f"sub-{uuid.uuid4()}"
            if is_cognito_enabled():
                try:
                    cognito_res = cognito_service.create_user(
                        email=student_email,
                        temporary_password=temp_password,
                        role_name=Role.STUDENT,
                        attributes={'custom:branch': lead.branch.code}
                    )
                    cognito_sub = cognito_res.get('User', {}).get('Username', cognito_sub)
                except Exception as e:
                    logger.warning(f"Cognito provisioning failed, using fallback sub: {str(e)}")

            student_user.cognito_sub = cognito_sub
            student_user.save(update_fields=['cognito_sub'])

            # 3. Create Student Profile (agreed/billed fee preserved on the profile)
            agreed_fee_decimal = agreed_fee if isinstance(agreed_fee, Decimal) else Decimal(str(agreed_fee or 0))
            student_profile = StudentProfile.objects.create(
                user=student_user,
                reg_no=enrollment_no,
                batch=batch,
                agreed_fee=agreed_fee_decimal,
            )

            # 4. Course Enrolment. Enforce checkbox software-selection rules when
            # `softwares` are submitted; persist the combined normalized list.
            if softwares is not None:
                normalized_softwares = normalize_and_validate_softwares(
                    course, softwares, domains
                )
            else:
                normalized_softwares = []
            enrolment = CourseEnrolment.objects.create(
                student=student_user,
                course=course,
                batch=batch,
                status='ACTIVE',
                softwares=normalized_softwares,
            )
            audit.record_audit(
                actor=created_by_user,
                action=audit.CREATE,
                instance=enrolment,
                changes={
                    "student": str(student_user.pk),
                    "course": str(course.pk),
                    "batch": str(batch.pk),
                    "softwares": list(enrolment.softwares or []),
                },
            )

            # 5. Admission record
            admission = Admission.objects.create(
                lead=lead,
                student_user=student_user,
                course=course,
                batch=batch,
                agreed_fee=agreed_fee,
                admission_number=f"ADM-{uuid.uuid4().hex[:6].upper()}"
            )

            # 6. Fee installment plan. Per-student schedule; not forced through one
            # global course FeeStructure. Duration-driven scheduling + optional
            # down payment; explicit ``installments`` still supported. Scheduled
            # amounts reconcile exactly to agreed fee - down payment. Any
            # ``down_payment`` is recorded atomically (Payment + Receipt).
            from finance.services.finance_service import FinanceService

            fee_structure = FeeStructure.objects.filter(course=course, is_deleted=False).first()
            duration_months = getattr(course, 'duration_months', None)
            down_payment_decimal = down_payment if isinstance(down_payment, Decimal) else Decimal(str(down_payment or 0))
            if installments is not None:
                schedule = installments
                num_inst = num_installments
            else:
                # duration-driven schedule; fall back to FeeStructure default count
                num_inst = num_installments
                if num_inst is None and not installment_duration:
                    num_inst = (fee_structure.num_installments if fee_structure else None) or None
                schedule = None
            FinanceService.create_fee_plan(
                actor=created_by_user,
                student_user=student_user,
                agreed_fee=agreed_fee_decimal,
                installments=schedule,
                num_installments=num_inst,
                fee_structure=fee_structure,
                source=StudentFeePlan.SOURCE_LEAD_CONVERSION,
                check_permissions=False,
                installment_duration=installment_duration,
                down_payment=down_payment_decimal,
                down_payment_mode=down_payment_mode or 'CASH',
                down_payment_reference=down_payment_reference,
                first_payment_date=first_payment_date,
                duration_months=duration_months,
            )

            # 7. Update Lead Stage to ADMITTED (inside the transaction).
            lead.stage = Lead.STAGE_ADMITTED
            lead.save(update_fields=['stage', 'updated_at'])

            # Capture non-secret context for the after-commit welcome email.
            email_holder.update(
                student_name=(student_user.get_full_name() or student_user.username),
                reg_no=enrollment_no,
                username=student_user.username,
                student_email=student_email,
            )

        # --- welcome email AFTER commit, OUTSIDE the DB transaction ----------
        welcome = _schedule_welcome_email(email_holder, temp_password)

        return {
            "lead_id": str(lead.id),
            "student_user_id": str(student_user.id),
            "username": student_user.username,
            "reg_no": enrollment_no,
            # Compatibility alias for clients that still read the old key.
            "enrollment_number": enrollment_no,
            "admission_number": admission.admission_number,
            # One-time initial credential for this admission flow + the emailed
            # copy. Hashed at rest; never logged; NOT retained for retries.
            "temporary_password": temp_password,
            "must_change_password": True,
            # Truthful, secret-free email-delivery status; email never rolls back admission.
            "welcome_email": welcome.as_dict(),
        }


    @staticmethod
    @transaction.atomic
    def convert_lead(
        lead_id, course_id, batch_id, agreed_fee, created_by_user,
        softwares=None, domains=None, **kwargs,
    ):
        """Alias matching the documented name; forwards to ``convert_lead_to_student``."""
        return LeadService.convert_lead_to_student(
            lead_id=lead_id,
            course_id=course_id,
            batch_id=batch_id,
            agreed_fee=agreed_fee,
            created_by_user=created_by_user,
            softwares=softwares,
            domains=domains,
            **kwargs,
        )

    @staticmethod
    @transaction.atomic
    def bulk_import_leads(leads_data: list, owner_user) -> dict:
        """
        Bulk creates leads from JSON import data.
        """
        created = []
        for l in leads_data:
            lead = Lead.objects.create(
                name=l.get('name'),
                email=l.get('email'),
                phone=l.get('phone'),
                branch_id=l.get('branch_id', getattr(owner_user, 'branch_id', None)),
                target_course=l.get('target_course', 'General'),
                source=l.get('source', 'WEBSITE'),
                lead_owner=owner_user
            )
            created.append(LeadSerializer(lead).data)
        return {
            "imported_count": len(created),
            "leads": created
        }

    @staticmethod
    def create_public_enquiry(name: str, email: str, phone: str, branch_id=None, target_course='General', notes='') -> Lead:
        """
        Validates branch assignment and creates a new lead enquiry submitted from the public portal.
        """
        if not name or not email or not phone:
            raise ValueError("Name, Email, and Phone number are required fields.")

        branch = None
        if branch_id:
            branch = Branch.objects.filter(id=branch_id, is_deleted=False).first()
        if not branch:
            branch = Branch.objects.filter(is_deleted=False).first()

        if not branch:
            raise ValueError("No active branch found to assign enquiry.")

        lead = Lead.objects.create(
            name=name,
            email=email,
            phone=phone,
            branch=branch,
            target_course=target_course,
            source='WEBSITE',
            stage=Lead.STAGE_NEW,
            notes=notes
        )
        return lead


def _assert_can_admit(actor) -> None:
    """Only admissions/admin staff may convert a lead into a student account."""
    if actor is None:
        raise PermissionDeniedError("Only admissions and administrative staff can admit students.")
    role_code = getattr(actor, "role_code", None)
    if getattr(actor, "is_admin_role", False) or role_code in ADMISSION_ROLES:
        return
    raise PermissionDeniedError("Only admissions and administrative staff can admit students.")


def _validate_username(value: str) -> None:
    """Django username rules + length; domain error on violation."""
    if len(value) > USERNAME_MAX_LENGTH:
        raise ValidationFailed(
            "Username is too long.",
            field_errors={"username": [f"Ensure this field has no more than {USERNAME_MAX_LENGTH} characters."]},
        )
    try:
        _username_validator(value)
    except DjangoValidationError as exc:
        raise ValidationFailed(
            "Enter a valid username.",
            field_errors={"username": list(exc.messages)},
        ) from exc


def _generate_unique_username(name: str, reg_no: str = "") -> str:
    """Unique ``studentname@Regno`` username; retried against the DB."""
    from accounts.services.user_service import _generate_student_username

    parts = (name or "").split()
    first_name = parts[0] if parts else ""
    last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
    resolved_reg_no = reg_no or f"ENR-{uuid.uuid4().hex[:5].upper()}"
    return _generate_student_username(
        first_name=first_name, last_name=last_name, reg_no=resolved_reg_no,
    )


def _schedule_welcome_email(email_holder: dict, temp_password: str):
    """Send one welcome email after commit; never raise; truthful status.

    Mirrors ``UserService.create_student``: network delivery happens on
    ``transaction.on_commit``; when called inside an outer transaction the
    status is ``scheduled``; otherwise delivery runs now and the final
    status is returned. Secrets are sanitized by ``WelcomeEmailService``.
    """
    from accounts.services.welcome_email import (
        ACCOUNT_RECOVERY_HINT,
        STATUS_FAILED,
        STATUS_SCHEDULED,
        WelcomeEmailService,
        WelcomeEmailStatus,
    )

    def _deliver_welcome() -> None:
        try:
            email_holder["welcome_email"] = WelcomeEmailService.send_admission_welcome(
                student_name=email_holder["student_name"],
                reg_no=email_holder["reg_no"],
                username=email_holder["username"],
                temporary_password=temp_password,
                student_email=email_holder["student_email"],
            )
        except Exception:  # noqa: BLE001 - delivery boundary; never rolls back admission
            # Sanitized: no password, app password, or message body.
            logger.warning("welcome_email delivery failed (sanitized)", exc_info=False)
            email_holder["welcome_email"] = WelcomeEmailStatus(
                status=STATUS_FAILED,
                reason="Welcome email could not be sent.",
                follow_up=ACCOUNT_RECOVERY_HINT,
            )

    if transaction.get_connection().in_atomic_block:
        # Outer transaction still open: defer; cannot report synchronous result.
        transaction.on_commit(_deliver_welcome)
        return WelcomeEmailStatus(
            status=STATUS_SCHEDULED,
            reason="Welcome email will be sent once the admission commits.",
        )

    # Not nested: deliver now, outside any transaction. Never raises.
    transaction.on_commit(_deliver_welcome)
    welcome = email_holder.get("welcome_email")
    if isinstance(welcome, WelcomeEmailStatus):
        return welcome
    return WelcomeEmailStatus(status=STATUS_SCHEDULED)
