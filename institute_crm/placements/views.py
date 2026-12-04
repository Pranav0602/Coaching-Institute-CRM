"""HTTP layer for placements. Thin views; business rules live in PlacementService."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from institute_crm.audit import client_ip
from institute_crm.pagination import OptionalPageNumberPagination
from placements.models import JobOffer, PlacementApplication
from placements.serializers import (
    JobOfferSerializer,
    JobOfferUpdateSerializer,
    JobOfferWriteSerializer,
    PlacementAlertSerializer,
    PlacementApplicationSerializer,
    PlacementApplicationStatusSerializer,
    PlacementProfileSerializer,
    PlacementProfileWriteSerializer,
    PlacementSummarySerializer,
    SendBatchAlertSerializer,
)
from placements.services import PlacementService, assert_placement_manager, is_placement_manager
from users_profiles.models import StudentProfile
from users_profiles.serializers import StudentProfileSerializer


def _is_student(user) -> bool:
    return getattr(user, "role_code", None) == Role.STUDENT


class JobOfferViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    pagination_class = OptionalPageNumberPagination

    def get_queryset(self):
        params = self.request.query_params
        qs = PlacementService.scoped_offers(self.request.user)
        if _is_student(self.request.user):
            qs = qs.filter(status=JobOffer.STATUS_OPEN)
        # Offer-level filters apply to listing only; never narrow get_object().
        if self.action == "list":
            if params.get("status"):
                qs = qs.filter(status=params["status"].strip().upper())
            if params.get("branch_id"):
                qs = qs.filter(branch_id=params["branch_id"])
            if params.get("job_type"):
                qs = qs.filter(job_type=params["job_type"].strip().upper())
            if params.get("work_mode"):
                qs = qs.filter(work_mode=params["work_mode"].strip().upper())
            if params.get("search"):
                term = params["search"].strip()
                from django.db.models import Q
                qs = qs.filter(Q(company_name__icontains=term) | Q(job_title__icontains=term) | Q(location__icontains=term))
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return JobOfferWriteSerializer
        if self.action in ("update", "partial_update"):
            return JobOfferUpdateSerializer
        return JobOfferSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action == "retrieve" and is_placement_manager(self.request.user):
            context["with_eligible_counts"] = True
        return context

    # ------------------------------------------------------- CRUD (staff)

    def create(self, request, *args, **kwargs):
        assert_placement_manager(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        offer = PlacementService.create_offer(request.user, dict(serializer.validated_data), ip_address=client_ip(request))
        return Response(JobOfferSerializer(offer, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        assert_placement_manager(request.user)
        offer = self.get_object()
        serializer = self.get_serializer(offer, data=request.data, partial=kwargs.get("partial", False))
        serializer.is_valid(raise_exception=True)
        updated = PlacementService.update_offer(request.user, offer, dict(serializer.validated_data), ip_address=client_ip(request))
        return Response(JobOfferSerializer(updated, context=self.get_serializer_context()).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        assert_placement_manager(request.user)
        offer = self.get_object()
        PlacementService.soft_delete_offer(request.user, offer, ip_address=client_ip(request))
        return Response(status=status.HTTP_204_NO_CONTENT)

    # --------------------------------------------------- offer lifecycle

    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        offer = self.get_object()
        updated = PlacementService.set_offer_status(
            request.user, offer, request.data.get("status"), ip_address=client_ip(request),
        )
        return Response(JobOfferSerializer(updated, context=self.get_serializer_context()).data)

    # ------------------------------------------- student actions (STUDENT)

    @action(detail=False, methods=["get"], url_path="eligible")
    def eligible(self, request):
        offers = PlacementService.eligible_offers_for_student(request.user)
        page = self.paginate_queryset(offers)
        if page is not None:
            return self.get_paginated_response(JobOfferSerializer(page, many=True, context=self.get_serializer_context()).data)
        return Response(JobOfferSerializer(offers, many=True, context=self.get_serializer_context()).data)

    @action(detail=False, methods=["get"], url_path="interested")
    def interested(self, request):
        apps = list(PlacementService.interested_offers_for_student(request.user))
        offers = [a.job_offer for a in apps]
        return Response(JobOfferSerializer(offers, many=True, context=self.get_serializer_context()).data)

    @action(detail=False, methods=["get"], url_path="applied")
    def applied(self, request):
        apps = PlacementService.applied_offers_for_student(request.user)
        page = self.paginate_queryset(apps)
        serializer = PlacementApplicationSerializer
        if page is not None:
            return self.get_paginated_response(serializer(page, many=True, context=self.get_serializer_context()).data)
        return Response(serializer(apps, many=True, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="mark-interested")
    def mark_interested(self, request, pk=None):
        app = PlacementService.mark_interested(request.user, pk, ip_address=client_ip(request))
        return Response(PlacementApplicationSerializer(app, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="unmark-interested")
    def unmark_interested(self, request, pk=None):
        PlacementService.unmark_interested(request.user, pk, ip_address=client_ip(request))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="apply")
    def apply(self, request, pk=None):
        app = PlacementService.apply(
            request.user, pk, remarks=request.data.get("remarks"), ip_address=client_ip(request),
        )
        return Response(PlacementApplicationSerializer(app, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="withdraw")
    def withdraw(self, request, pk=None):
        app = PlacementService.withdraw(request.user, pk, ip_address=client_ip(request))
        return Response(PlacementApplicationSerializer(app, context=self.get_serializer_context()).data)

    # ------------------------------------------------- HR pipeline views

    @action(detail=True, methods=["get"], url_path="applicants")
    def applicants(self, request, pk=None):
        offer = self.get_object()
        params = request.query_params
        readiness = params.get("readiness") or params.get("is_placement_eligible")
        if readiness in ("1", "true", "yes"):
            readiness = True
        elif readiness in ("0", "false", "no"):
            readiness = False
        else:
            readiness = None
        apps = PlacementService.applicants(
            request.user, offer,
            status=params.get("status"),
            batch_id=params.get("batch_id"),
            readiness=readiness,
            search=params.get("search"),
        )
        page = self.paginate_queryset(apps)
        serializer = PlacementApplicationSerializer
        if page is not None:
            return self.get_paginated_response(serializer(page, many=True, context=self.get_serializer_context()).data)
        return Response(serializer(apps, many=True, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get"], url_path="eligible-students")
    def eligible_students(self, request, pk=None):
        offer = self.get_object()
        assert_placement_manager(request.user)
        students = PlacementService.eligible_student_list(request.user, offer)
        serializer = StudentProfileSerializer(students, many=True, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="send-alert")
    def send_alert(self, request, pk=None):
        """Send a placement alert to specific batches (defaults to this offer's targeted batches)."""
        offer = self.get_object()
        assert_placement_manager(request.user)
        data = request.data if isinstance(request.data, dict) else {}
        batch_ids = data.get("batch_ids")
        if not batch_ids:
            batch_ids = [str(b.pk) for b in offer.target_batches.all() if not b.is_deleted]
        serializer = SendBatchAlertSerializer(data={
            **data,
            "batch_ids": batch_ids,
            "job_offer_id": str(offer.pk),
            "title": data.get("title") or f"New opportunity: {offer.company_name} - {offer.job_title}",
            "message": data.get("message") or (offer.description or f"{offer.company_name} is hiring for {offer.job_title}."),
        })
        serializer.is_valid(raise_exception=True)
        alert = PlacementService.send_batch_alert(
            request.user,
            batch_ids=serializer.validated_data["batch_ids"],
            title=serializer.validated_data["title"],
            message=serializer.validated_data["message"],
            channel=serializer.validated_data.get("channel", "IN_APP"),
            target_audience=serializer.validated_data.get("target_audience", "STUDENTS"),
            job_offer_id=str(offer.pk),
            template_key=serializer.validated_data.get("template_key", ""),
            template_parameters=serializer.validated_data.get("template_parameters") or {},
            ip_address=client_ip(request),
        )
        return Response(PlacementAlertSerializer(alert, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)


class PlacementApplicationViewSet(viewsets.ReadOnlyModelViewSet):
    """Applications. Reads scoped to own (student) or managed offers (staff)."""

    serializer_class = PlacementApplicationSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = OptionalPageNumberPagination

    def get_queryset(self):
        from placements.models import PlacementApplication
        from institute_crm.utils import active
        user = self.request.user
        qs = active(PlacementApplication).select_related("job_offer", "student", "student__user", "student__batch").order_by("-created_at")
        if _is_student(user):
            from users_profiles.models import StudentProfile
            student = active(StudentProfile).filter(user_id=user.pk).first()
            return qs.filter(student=student) if student else qs.none()
        assert_placement_manager(user)
        # Staff scope: applications whose offer is in scope (or institute-wide)
        offers = PlacementService.scoped_offers(user)
        return qs.filter(job_offer__in=offers)

    @action(detail=True, methods=["patch", "post"], url_path="status")
    def set_status(self, request, pk=None):
        serializer = PlacementApplicationStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        app = PlacementService.update_application_status(
            request.user, pk, serializer.validated_data, ip_address=client_ip(request),
        )
        return Response(PlacementApplicationSerializer(app, context=self.get_serializer_context()).data)


class PlacementAlertViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PlacementAlertSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = OptionalPageNumberPagination

    def get_queryset(self):
        params = self.request.query_params
        return PlacementService.alerts_for_actor(
            self.request.user, job_offer_id=params.get("job_offer_id") or params.get("job_offer"),
        )

    @action(detail=False, methods=["post"], url_path="send-batch")
    def send_batch(self, request):
        assert_placement_manager(request.user)
        serializer = SendBatchAlertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        alert = PlacementService.send_batch_alert(
            request.user,
            batch_ids=serializer.validated_data["batch_ids"],
            title=serializer.validated_data["title"],
            message=serializer.validated_data["message"],
            channel=serializer.validated_data.get("channel", "IN_APP"),
            target_audience=serializer.validated_data.get("target_audience", "STUDENTS"),
            job_offer_id=str(serializer.validated_data["job_offer_id"]) if serializer.validated_data.get("job_offer_id") else None,
            template_key=serializer.validated_data.get("template_key", ""),
            template_parameters=serializer.validated_data.get("template_parameters") or {},
            ip_address=client_ip(request),
        )
        return Response(PlacementAlertSerializer(alert, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)


class StudentPlacementViewSet(viewsets.GenericViewSet):
    """HR/staff view of students' placement data (branch-scoped).

    GenericViewSet (not plain ViewSet) so drf-spectacular can resolve the
    serializer; runtime behaviour is unchanged - `list`/`retrieve` return
    StudentProfile, `placement-status` returns PlacementProfile,
    `placement-summary` returns a structured dict.
    """

    permission_classes = [IsAuthenticated]
    # Registration numbers can contain slashes (e.g. ENR/BR/2026/001). Custom
    # actions are also registered explicitly before the greedy detail route
    # (see placements.urls).
    lookup_value_regex = r'.+'
    # Schema + introspection; data access goes through PlacementService scoping.
    queryset = StudentProfile.objects.none()
    serializer_class = StudentProfileSerializer

    def get_serializer_class(self):
        # Per-action serializers; `@extend_schema` on actions overrides request
        # shape for schema generation without affecting runtime parsing here.
        return self.serializer_class

    def list(self, request):
        params = request.query_params
        readiness = params.get("is_placement_eligible") or params.get("readiness")
        if readiness in ("1", "true", "yes"):
            readiness = True
        elif readiness in ("0", "false", "no"):
            readiness = False
        else:
            readiness = None
        students = PlacementService.placement_students(
            request.user,
            batch_id=params.get("batch_id"),
            branch_id=params.get("branch_id"),
            placement_status=params.get("placement_status"),
            is_placement_eligible=readiness,
            search=params.get("search"),
        )
        serializer = StudentProfileSerializer(students, many=True, context={"request": request})
        return Response(serializer.data)

    def retrieve(self, request, pk=None):
        student = PlacementService.get_student_for_actor(request.user, pk, require_manager=True)
        return Response(StudentProfileSerializer(student, context={"request": request}).data)

    @extend_schema(
        request=PlacementProfileWriteSerializer,
        responses=PlacementProfileSerializer,
    )
    @action(detail=True, methods=["patch", "post"], url_path="placement-status")
    def placement_status(self, request, pk=None):
        serializer = PlacementProfileWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        profile = PlacementService.update_student_placement_status(
            request.user, pk, serializer.validated_data, ip_address=client_ip(request),
        )
        return Response(PlacementProfileSerializer(profile, context={"request": request}).data)

    @extend_schema(responses=PlacementSummarySerializer)
    @action(detail=True, methods=["get"], url_path="placement-summary")
    def placement_summary(self, request, pk=None):
        student = PlacementService.get_student_for_actor(request.user, pk, require_manager=True)
        return Response(PlacementService.placement_summary_for_student(student, actor=request.user))


class MyPlacementProfileView(APIView):
    """GET/PATCH the calling student's own placement profile."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_student(request.user):
            assert_placement_manager(request.user)
        from institute_crm.utils import active
        from users_profiles.models import StudentProfile
        if _is_student(request.user):
            student = active(StudentProfile).filter(user_id=request.user.pk).first()
            if student is None:
                return Response({"detail": "No student profile is linked to this account."}, status=status.HTTP_404_NOT_FOUND)
            profile = PlacementService.get_placement_profile(student, create=True)
            return Response(PlacementProfileSerializer(profile, context={"request": request}).data)
        return Response({"detail": "Only students have a personal placement profile."}, status=status.HTTP_403_FORBIDDEN)

    def patch(self, request):
        if not _is_student(request.user):
            assert_placement_manager(request.user)
        serializer = PlacementProfileWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if not _is_student(request.user):
            # Staff must use /placements/students/{reg_no}/placement-status/.
            return Response({"detail": "Students update their own profile here."}, status=status.HTTP_403_FORBIDDEN)
        profile = PlacementService.update_placement_profile(
            request.user, data, ip_address=client_ip(request),
        )
        return Response(PlacementProfileSerializer(profile, context={"request": request}).data)


class MyPlacementSummaryView(APIView):
    """GET the calling student's placement summary (or a staff member's view of it)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from institute_crm.utils import active
        from users_profiles.models import StudentProfile
        if _is_student(request.user):
            student = active(StudentProfile).filter(user_id=request.user.pk).first()
            if student is None:
                return Response({"detail": "No student profile is linked to this account."}, status=status.HTTP_404_NOT_FOUND)
        else:
            assert_placement_manager(request.user)
            reg_no = request.query_params.get("reg_no")
            if not reg_no:
                return Response({"detail": "reg_no query param is required."}, status=status.HTTP_400_BAD_REQUEST)
            student = PlacementService.get_student_for_actor(request.user, reg_no, require_manager=True)
        return Response(PlacementService.placement_summary_for_student(student, actor=request.user))


class PlacementMetricsView(APIView):
    """Branch-scoped placement metrics (HR / BRANCH_ADMIN / SUPER_ADMIN)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        assert_placement_manager(request.user)
        branch_id = request.query_params.get("branch_id")
        from institute_crm.analytics_service import DashboardAnalyticsService
        return Response(DashboardAnalyticsService.placement_metrics(request.user, branch_id=branch_id))
