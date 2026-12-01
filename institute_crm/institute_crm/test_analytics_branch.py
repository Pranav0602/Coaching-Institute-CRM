"""Branch scoping for dashboard analytics (`branch_id`)."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from academics.models import Batch, Course, CourseEnrolment
from accounts.models import Branch, Role, User
from finance.models import Payment
from institute_crm.analytics_service import DashboardAnalyticsService


class DashboardBranchScopeTests(TestCase):
    def setUp(self):
        role_admin, _ = Role.objects.get_or_create(code="SUPER_ADMIN", defaults={"name": "Super Admin"})
        role_student, _ = Role.objects.get_or_create(code="STUDENT", defaults={"name": "Student"})
        self.branch_a = Branch.objects.create(code="AA", name="Alpha", city="X", address="x", phone="1", email="a@x.com")
        self.branch_b = Branch.objects.create(code="BB", name="Beta", city="Y", address="y", phone="2", email="b@x.com")
        self.admin = User.objects.create_user(username="root", password="x", role=role_admin)
        self.course = Course.objects.create(code="C1", title="Course", total_fee=Decimal("100"))
        today = timezone.localdate()
        self.batch_a = Batch.objects.create(
            course=self.course, branch=self.branch_a, code="BA", name="BatchA",
            start_date=today - timedelta(days=10), end_date=today + timedelta(days=10),
        )
        self.batch_b = Batch.objects.create(
            course=self.course, branch=self.branch_b, code="BB1", name="BatchB",
            start_date=today - timedelta(days=10), end_date=today + timedelta(days=10),
        )
        self.student_a = User.objects.create_user(
            username="sa", password="x", role=role_student, branch=self.branch_a, is_active=True)
        self.student_b = User.objects.create_user(
            username="sb", password="x", role=role_student, branch=self.branch_b, is_active=True)
        CourseEnrolment.objects.create(student=self.student_a, course=self.course, batch=self.batch_a, status="ACTIVE")
        CourseEnrolment.objects.create(student=self.student_b, course=self.course, batch=self.batch_b, status="ACTIVE")
        Payment.objects.create(student=self.student_a, amount=Decimal("500"), reference_number="RA")
        Payment.objects.create(student=self.student_b, amount=Decimal("900"), reference_number="RB")

    def test_unfiltered_shows_every_branch(self):
        out = DashboardAnalyticsService.dashboard(self.admin)
        self.assertEqual(out["cards"]["total_students"], 2)
        self.assertEqual(len(out["charts"]["branch_performance"]), 2)
        self.assertTrue(out["scope"]["all_branches"])

    def test_branch_filter_narrows_every_section(self):
        out = DashboardAnalyticsService.dashboard(self.admin, branch_id=str(self.branch_a.pk))
        # summary cards
        self.assertEqual(out["cards"]["total_students"], 1)
        self.assertEqual(out["cards"]["total_fee_collection"], Decimal("500"))
        self.assertEqual(out["cards"]["active_batches"], 1)
        # scope is reported honestly
        self.assertEqual(out["scope"]["branch_id"], str(self.branch_a.pk))
        self.assertEqual(out["scope"]["branch_name"], "Alpha")
        self.assertFalse(out["scope"]["all_branches"])
        # charts
        perf = out["charts"]["branch_performance"]
        self.assertEqual(len(perf), 1)
        self.assertEqual(perf[0]["branch_id"], str(self.branch_a.pk))
        self.assertEqual(perf[0]["students"], 1)
        self.assertEqual(perf[0]["revenue"], Decimal("500"))
        self.assertEqual(out["charts"]["growth_and_revenue"][-1]["admissions"], 0)
        # activity lists
        activity = out["charts"]["recent_activity"]
        for item in activity:
            self.assertEqual(item["branch"], "Alpha")

    def test_branch_filter_other_branch(self):
        out = DashboardAnalyticsService.dashboard(self.admin, branch_id=str(self.branch_b.pk))
        self.assertEqual(out["cards"]["total_students"], 1)
        self.assertEqual(out["cards"]["total_fee_collection"], Decimal("900"))
        perf = out["charts"]["branch_performance"]
        self.assertEqual(len(perf), 1)
        self.assertEqual(perf[0]["branch_id"], str(self.branch_b.pk))

    def test_unknown_branch_fails_closed(self):
        out = DashboardAnalyticsService.dashboard(
            self.admin, branch_id="00000000-0000-0000-0000-000000000000")
        self.assertEqual(out["cards"]["total_students"], 0)
        self.assertEqual(out["cards"]["total_fee_collection"], Decimal("0"))
        self.assertEqual(out["charts"]["branch_performance"], [])
        self.assertEqual(out["charts"]["recent_activity"], [])

    def test_branch_filter_cannot_widen_scope(self):
        # a non-global caller cannot use branch_id to read another branch
        role_admin, _ = Role.objects.get_or_create(code="BRANCH_ADMIN", defaults={"name": "Branch Admin"})
        branch_admin = User.objects.create_user(
            username="ba", password="x", role=role_admin, branch=self.branch_a, is_active=True)
        out = DashboardAnalyticsService.dashboard(branch_admin, branch_id=str(self.branch_b.pk))
        self.assertEqual(out["cards"]["total_students"], 0)
        self.assertEqual(out["cards"]["total_fee_collection"], Decimal("0"))
        self.assertEqual(out["charts"]["recent_activity"], [])
