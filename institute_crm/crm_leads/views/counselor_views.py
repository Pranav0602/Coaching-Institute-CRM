from django.db.models import Q, Count
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from crm_leads.models import Lead, FollowUp, CounsellingNote, Admission, Visitor
from crm_leads.serializers import (
    LeadSerializer, FollowUpSerializer, CounsellingNoteSerializer, 
    AdmissionSerializer, VisitorSerializer, LeadConvertSerializer
)
from crm_leads.services.lead_service import LeadService
from accounts.models import Role
from institute_crm.exceptions import DomainError

class LeadViewSet(viewsets.ModelViewSet):
    queryset = Lead.objects.filter(is_deleted=False).select_related('branch', 'lead_owner')
    serializer_class = LeadSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        stage = self.request.query_params.get('stage')
        branch_id = self.request.query_params.get('branch_id')
        course_id = self.request.query_params.get('course_id')
        if stage:
            qs = qs.filter(stage=stage)
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        if course_id:
            qs = qs.filter(course_id=course_id)
        role_code = getattr(self.request.user.role, "code", None) if self.request.user.role else None
        if role_code == Role.ADMISSION_COUNSELOR:
            # Legacy counselor view: own leads plus unassigned enquiries.
            qs = qs.filter(Q(lead_owner=self.request.user) | Q(lead_owner__isnull=True))
        elif role_code == Role.RECEPTIONIST:
            # Reception runs the whole pipeline for its own campus. Fails closed when no
            # branch is assigned rather than exposing every branch's leads.
            branch_id = getattr(self.request.user, "branch_id", None)
            qs = qs.filter(branch_id=branch_id) if branch_id else qs.none()
        return qs

    @action(detail=False, methods=['get'], url_path='stage-counts')
    def stage_counts(self, request):
        counts = self.get_queryset().values('stage').annotate(count=Count('id'))
        result = {}
        for c in counts:
            result[c['stage']] = c['count']
        return Response(result, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='convert')
    def convert_to_student(self, request, pk=None):
        serializer = LeadConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            res = LeadService.convert_lead_to_student(
                lead_id=pk,
                course_id=serializer.validated_data['course_id'],
                batch_id=serializer.validated_data['batch_id'],
                agreed_fee=serializer.validated_data['agreed_fee'],
                created_by_user=request.user,
                installment_duration=serializer.validated_data.get('installment_duration'),
                down_payment=serializer.validated_data.get('down_payment') or 0,
                down_payment_mode=serializer.validated_data.get('down_payment_mode') or 'CASH',
                down_payment_reference=serializer.validated_data.get('down_payment_reference'),
                first_payment_date=serializer.validated_data.get('first_payment_date'),
                num_installments=serializer.validated_data.get('num_installments'),
                installments=serializer.validated_data.get('installments'),
                softwares=serializer.validated_data.get('softwares'),
                domains=serializer.validated_data.get('domains'),
                username=serializer.validated_data.get('username'),
                password=serializer.validated_data.get('password'),
                username_mode=serializer.validated_data.get('username_mode'),
            )
            return Response(res, status=status.HTTP_201_CREATED)
        except DomainError:
            # ValidationFailed / ConflictError / PermissionDeniedError -> handled
            # by institute_crm.renderers.custom_exception_handler with proper codes.
            raise
        except Exception as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'], url_path='bulk-import')
    def bulk_import(self, request):
        leads_data = request.data.get('leads', [])
        result = LeadService.bulk_import_leads(
            leads_data=leads_data,
            owner_user=request.user
        )
        return Response(result, status=status.HTTP_200_OK)


class FollowUpViewSet(viewsets.ModelViewSet):
    queryset = FollowUp.objects.filter(is_deleted=False).select_related('lead', 'counselor')
    serializer_class = FollowUpSerializer
    permission_classes = [IsAuthenticated]


class CounsellingNoteViewSet(viewsets.ModelViewSet):
    queryset = CounsellingNote.objects.filter(is_deleted=False).select_related('lead', 'author')
    serializer_class = CounsellingNoteSerializer
    permission_classes = [IsAuthenticated]


class AdmissionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Admission.objects.filter(is_deleted=False).select_related('lead', 'student_user', 'course', 'batch')
    serializer_class = AdmissionSerializer
    permission_classes = [IsAuthenticated]


class VisitorViewSet(viewsets.ModelViewSet):
    queryset = Visitor.objects.filter(is_deleted=False).select_related('branch', 'host_staff')
    serializer_class = VisitorSerializer
    permission_classes = [IsAuthenticated]
