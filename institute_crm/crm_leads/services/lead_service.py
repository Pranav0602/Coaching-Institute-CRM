"""
Lead Management & Conversion Service Layer
Encapsulates business logic for Lead workflows, follow-ups, auto-conversion to Student accounts, bulk importing, and public enquiries.
"""
import uuid
import logging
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
from aws_services.ses_sns_service import notification_service

logger = logging.getLogger('institute_crm.leads')

class LeadService:
    @staticmethod
    @transaction.atomic
    def convert_lead_to_student(
        lead_id, course_id, batch_id, agreed_fee, created_by_user,
        installment_duration=None, down_payment=0, down_payment_mode='CASH',
        down_payment_reference=None, first_payment_date=None, num_installments=None,
        installments=None, softwares=None, domains=None,
    ):
        """
        Automated Lead Conversion Workflow:
        1. Validates Lead existence and stage.
        2. Creates Student User account.
        3. Provisions AWS Cognito User.
        4. Creates StudentProfile & CourseEnrolment.
        5. Generates Fee Installments.
        6. Sends Welcome Email via AWS SES.
        7. Updates Lead stage to 'Admitted'.
        """
        lead = Lead.objects.select_for_update().get(id=lead_id)
        if lead.stage == Lead.STAGE_ADMITTED:
            raise ValueError(f"Lead '{lead.name}' is already admitted.")

        course = Course.objects.get(id=course_id)
        batch = Batch.objects.get(id=batch_id)
        student_role = Role.objects.get(code=Role.STUDENT)

        # 1. Username and Temporary Password generation
        clean_name = "".join(e for e in lead.name.lower() if e.isalnum())
        username = f"std_{clean_name[:8]}_{uuid.uuid4().hex[:4]}"
        temp_password = f"Pass@{uuid.uuid4().hex[:6]}"

        # 2. Create Django User
        student_user = User.objects.create_user(
            username=username,
            email=lead.email,
            password=temp_password,
            first_name=lead.name.split()[0],
            last_name=" ".join(lead.name.split()[1:]) if len(lead.name.split()) > 1 else "",
            role=student_role,
            branch=lead.branch,
            phone=lead.phone
        )

        # 3. Provision AWS Cognito User (skipped unless COGNITO_ENABLED=true)
        cognito_sub = f"sub-{uuid.uuid4()}"
        if is_cognito_enabled():
            try:
                cognito_res = cognito_service.create_user(
                    email=lead.email,
                    temporary_password=temp_password,
                    role_name=Role.STUDENT,
                    attributes={'custom:branch': lead.branch.code}
                )
                cognito_sub = cognito_res.get('User', {}).get('Username', cognito_sub)
            except Exception as e:
                logger.warning(f"Cognito provisioning failed, using fallback sub: {str(e)}")

        student_user.cognito_sub = cognito_sub
        student_user.save()

        # 4. Create Student Profile (agreed/billed fee preserved on the profile)
        enrollment_no = f"ENR/{lead.branch.code}/{timezone.now().year}/{uuid.uuid4().hex[:5].upper()}"
        agreed_fee_decimal = agreed_fee if isinstance(agreed_fee, Decimal) else Decimal(str(agreed_fee or 0))
        student_profile = StudentProfile.objects.create(
            user=student_user,
            reg_no=enrollment_no,
            batch=batch,
            agreed_fee=agreed_fee_decimal,
        )

        # 5. Course Enrolment. Enforce checkbox software-selection rules when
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

        # 6. Admission record
        admission = Admission.objects.create(
            lead=lead,
            student_user=student_user,
            course=course,
            batch=batch,
            agreed_fee=agreed_fee,
            admission_number=f"ADM-{uuid.uuid4().hex[:6].upper()}"
        )

        # 7. Fee installment plan. Per-student schedule; not forced through one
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

        # 8. Dispatch Welcome Email via AWS SESDownload Qwen
        # For Mobile
        # Chat on the go, have voice conversations, and ask about photos
        
        email_body = f"""
        <h2>Welcome to {lead.branch.name} Coaching Institute!</h2>
        <p>Dear {lead.name},</p>
        <p>Congratulations! Your admission for <strong>{course.title}</strong> has been successfully processed.</p>
        <p>Here are your login credentials for the Student Portal:</p>
        <ul>
            <li><strong>Portal URL:</strong> https://crm.coachinginstitute.com/login</li>
            <li><strong>Username:</strong> {username}</li>
            <li><strong>Temporary Password:</strong> {temp_password}</li>
            <li><strong>Reg No:</strong> {enrollment_no}</li>
            <li><strong>Batch:</strong> {batch.name}</li>
        </ul>
        <p>Please change your password upon your first login.</p>
        <br>
        <p>Best regards,<br>Admission Desk, {lead.branch.name}</p>
        """
        try:
            notification_service.send_email(
                recipient_email=lead.email,
                subject=f"Welcome to {lead.branch.name} - Student Credentials",
                body_html=email_body
            )
        except Exception:
            logger.warning("Welcome email failed; admission retained", exc_info=True)

        # 9. Update Lead Stage to ADMITTED
        lead.stage = Lead.STAGE_ADMITTED
        lead.save()

        return {
            "lead_id": str(lead.id),
            "student_user_id": str(student_user.id),
            "username": username,
            "reg_no": enrollment_no,
            # Compatibility alias for clients that still read the old key.
            "enrollment_number": enrollment_no,
            "admission_number": admission.admission_number,
            "temporary_password": temp_password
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
