from rest_framework import serializers
from crm_leads.models import Lead, FollowUp, CounsellingNote, Admission, Visitor
from accounts.serializers import BranchSerializer, UserSerializer

class LeadSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)
    lead_owner_name = serializers.CharField(source='lead_owner.get_full_name', read_only=True)
    course_title = serializers.CharField(source='course.title', read_only=True)
    course_code = serializers.CharField(source='course.code', read_only=True)
    batch_name = serializers.CharField(source='batch.name', read_only=True)
    batch_code = serializers.CharField(source='batch.code', read_only=True)

    class Meta:
        model = Lead
        fields = [
            'id', 'name', 'email', 'phone', 'branch', 'branch_name',
            'course', 'course_title', 'course_code',
            'batch', 'batch_name', 'batch_code',
            'target_course', 'source', 'stage', 'lead_owner', 'lead_owner_name',
            'notes', 'demo_schedule_date', 'created_at', 'updated_at'
        ]


class FollowUpSerializer(serializers.ModelSerializer):
    counselor_name = serializers.CharField(source='counselor.get_full_name', read_only=True)

    class Meta:
        model = FollowUp
        fields = ['id', 'lead', 'counselor', 'counselor_name', 'scheduled_date', 'status', 'remarks', 'created_at']


class CounsellingNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.get_full_name', read_only=True)

    class Meta:
        model = CounsellingNote
        fields = ['id', 'lead', 'author', 'author_name', 'note', 'created_at']


class AdmissionSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student_user.get_full_name', read_only=True)
    course_title = serializers.CharField(source='course.title', read_only=True)
    batch_name = serializers.CharField(source='batch.name', read_only=True)

    class Meta:
        model = Admission
        fields = [
            'id', 'lead', 'student_user', 'student_name', 'course', 
            'course_title', 'batch', 'batch_name', 'admission_date', 
            'agreed_fee', 'admission_number'
        ]


class VisitorSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)
    host_staff_name = serializers.CharField(source='host_staff.get_full_name', read_only=True)

    class Meta:
        model = Visitor
        fields = [
            'id', 'visitor_name', 'phone', 'purpose', 'branch', 
            'branch_name', 'host_staff', 'host_staff_name', 
            'check_in', 'check_out'
        ]


class LeadConvertSerializer(serializers.Serializer):
    course_id = serializers.UUIDField()
    batch_id = serializers.UUIDField()
    agreed_fee = serializers.DecimalField(max_digits=10, decimal_places=2)
    # Duration-driven scheduling + down payment (all optional).
    installment_duration = serializers.ChoiceField(
        choices=['MONTHLY', 'ONE_AND_HALF_MONTHS', 'TWO_MONTHS', 'THREE_MONTHS'],
        required=False, allow_null=True,
    )
    down_payment = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, default=0)
    down_payment_mode = serializers.ChoiceField(
        choices=['CASH', 'UPI', 'CARD', 'BANK_TRANSFER'], required=False, default='CASH',
    )
    down_payment_reference = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    first_payment_date = serializers.DateField(required=False, allow_null=True)
    num_installments = serializers.IntegerField(required=False, min_value=1)
    installments = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)
    # SOFTWARES for the created course enrolment. For checkbox-configured
    # courses (duration_months >= 3 Civil/Electrical/Mechanical) selection rules
    # are enforced server-side; optional for legacy courses.
    softwares = serializers.ListField(child=serializers.CharField(allow_blank=False), required=False)
    # Optional explicit domain selections (Mechanical PGD); validated independently
    # and persisted combined into ``CourseEnrolment.softwares``.
    domains = serializers.ListField(child=serializers.CharField(allow_blank=False), required=False)
    # Initial student login credentials. Both optional:
        #   username - staff-supplied; stripped + validated + uniqueness-checked in
        #              LeadService; a unique `studentname@Regno` is generated if omitted/blank.
    #   password - staff-supplied initial password; must satisfy AUTH_PASSWORD_VALIDATORS
    #              in LeadService; a strong random temporary password is generated if
    #              omitted/blank. Write-only; never echoed by responses; stored hashed.
    username = serializers.CharField(required=False, allow_blank=True, max_length=150)
    username_mode = serializers.ChoiceField(
        choices=['default', 'custom'], required=False, allow_null=True,
    )
    password = serializers.CharField(
        required=False, allow_blank=True, min_length=8, write_only=True,
        style={'input_type': 'password'},
    )


class PublicLeadEnquirySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20)
    branch_id = serializers.UUIDField(required=False, allow_null=True)
    target_course = serializers.CharField(max_length=150, required=False, allow_blank=True, default='General')
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class PublicLeadEnquiryResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()
    lead = LeadSerializer()


class ErrorDetailSerializer(serializers.Serializer):
    detail = serializers.CharField()
