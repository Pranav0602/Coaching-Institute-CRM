from django.urls import include, path, re_path
from rest_framework.routers import DefaultRouter

from placements.views import (
    JobOfferViewSet,
    MyPlacementProfileView,
    MyPlacementSummaryView,
    PlacementAlertViewSet,
    PlacementApplicationViewSet,
    PlacementMetricsView,
    StudentPlacementViewSet,
)

router = DefaultRouter()
router.register(r"job-offers", JobOfferViewSet, basename="job-offer")
router.register(r"applications", PlacementApplicationViewSet, basename="placement-application")
router.register(r"alerts", PlacementAlertViewSet, basename="placement-alert")
router.register(r"students", StudentPlacementViewSet, basename="placement-student")

_student_action_view = StudentPlacementViewSet.as_view

urlpatterns = [
    # Student self-service placement profile.
    path("my-profile/", MyPlacementProfileView.as_view(), name="my-placement-profile"),
    path("my-summary/", MyPlacementSummaryView.as_view(), name="my-placement-summary"),
    # Branch-scoped placement analytics (HR / Branch Admin / Super Admin).
    path("analytics/", PlacementMetricsView.as_view(), name="placement-analytics"),
    # Registration numbers may contain slashes; register custom student actions
    # BEFORE the greedy `(?P<pk>.+)` detail route.
    re_path(
        r"^students/(?P<pk>.+)/placement-status/$",
        _student_action_view({"patch": "placement_status", "post": "placement_status"}),
        name="placement-student-placement-status-explicit",
    ),
    re_path(
        r"^students/(?P<pk>.+)/placement-summary/$",
        _student_action_view({"get": "placement_summary"}),
        name="placement-student-placement-summary-explicit",
    ),
    path("", include(router.urls)),
]
