"""
Dashboard endpoints.

Thin HTTP wrappers. All aggregation, scoping and role gating lives in
:mod:`institute_crm.analytics_service`.
"""
import uuid

from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from institute_crm.analytics_service import DashboardAnalyticsService
from institute_crm.exceptions import ValidationFailed
from institute_crm.viewsets import int_param


class DashboardScopeSerializer(serializers.Serializer):
    role = serializers.CharField(allow_null=True)
    branch_id = serializers.CharField(allow_null=True)
    branch_name = serializers.CharField(allow_null=True)
    all_branches = serializers.BooleanField()
    visible_batches = serializers.IntegerField()
    shows_finance = serializers.BooleanField()


class DashboardAnalyticsSerializer(serializers.Serializer):
    """Response shape of `DashboardAnalyticsService.dashboard`."""

    generated_at = serializers.DateTimeField()
    scope = DashboardScopeSerializer()
    cards = serializers.DictField()
    charts = serializers.DictField()


class DashboardAnalyticsView(APIView):
    """``GET /api/v1/analytics/dashboard/`` - cards and charts for the caller's scope.

    Figures are real. A metric with no underlying data returns ``0`` (or ``null`` for a
    percentage that has no denominator) rather than a plausible-looking placeholder.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="months",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description="Number of months for chart series (1-24, default 6).",
            ),
            OpenApiParameter(
                name="branch_id",
                type=OpenApiTypes.UUID,
                location=OpenApiParameter.QUERY,
                description=(
                    "Restrict every card, chart and table to a single branch. "
                    "Applied on top of (and can only narrow) the caller's scope."
                ),
            ),
        ],
        responses=DashboardAnalyticsSerializer,
    )
    def get(self, request):
        months = int_param(request.query_params.get("months"), default=6, maximum=24)
        branch_id = (request.query_params.get("branch_id") or "").strip() or None
        if branch_id is not None:
            try:
                uuid.UUID(str(branch_id))
            except (ValueError, AttributeError, TypeError) as exc:
                raise ValidationFailed(
                    "branch_id must be a valid branch UUID.",
                    field_errors={"branch_id": ["Not a valid UUID."]},
                ) from exc
        return Response(
            DashboardAnalyticsService.dashboard(
                request.user, months=months, branch_id=branch_id
            )
        )
