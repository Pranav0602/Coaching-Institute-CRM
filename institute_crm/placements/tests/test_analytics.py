"""Placement analytics metrics (branch-scoped)."""
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role
from institute_crm.analytics_service import DashboardAnalyticsService
from institute_crm.exceptions import PermissionDeniedError
from placements.models import JobOffer, PlacementApplication, PlacementProfile
from placements.services import PlacementService
from placements.tests.helpers import base_offer, enrol, make_batch, make_branch, make_course, make_student, make_user


class PlacementMetricsTests(TestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA")
        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)
        self.super = make_user("super", Role.SUPER_ADMIN, branch=self.branch_a)

        self.s1 = make_student("s1", self.branch_a, reg_no="R1", batch=self.batch_a, course=self.course)
        self.s2 = make_student("s2", self.branch_a, reg_no="R2", batch=self.batch_a, course=self.course)
        enrol(self.s1, self.course, self.batch_a)
        enrol(self.s2, self.course, self.batch_a)

        self.offer = base_offer(self.hr_a, branch=self.branch_a)
        self.app1 = PlacementApplication.objects.create(student=self.s1, job_offer=self.offer, status=PlacementApplication.APPLIED)
        self.app2 = PlacementApplication.objects.create(student=self.s2, job_offer=self.offer, status=PlacementApplication.INTERVIEW_SCHEDULED)

    def test_metric_keys(self):
        m = DashboardAnalyticsService.placement_metrics(self.hr_a)
        for key in ("open_offers", "total_applications", "interviews_scheduled", "placed_students", "placement_rate"):
            self.assertIn(key, m, key)

    def test_counts(self):
        m = DashboardAnalyticsService.placement_metrics(self.hr_a)
        self.assertEqual(m["open_offers"], 1)
        self.assertEqual(m["total_applications"], 2)
        self.assertEqual(m["interviews_scheduled"], 1)
        self.assertEqual(m["placed_students"], 0)
        self.assertEqual(m["placement_rate"], 0.0)

    def test_placed_students_and_rate(self):
        PlacementService.update_application_status(self.hr_a, self.app1.pk, {"status": "SELECTED"})
        m = DashboardAnalyticsService.placement_metrics(self.hr_a)
        self.assertEqual(m["placed_students"], 1)
        # 1 placed / 2 total students in branch
        self.assertEqual(m["placement_rate"], 50.0)

    def test_branch_scoping(self):
        # offer + students in branch B shouldn't count for HR in branch A
        hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        batch_b = make_batch(self.branch_b, self.course, code="BB")
        s_b = make_student("sb", self.branch_b, reg_no="RB", batch=batch_b, course=self.course)
        enrol(s_b, self.course, batch_b)
        offer_b = base_offer(hr_b, branch=self.branch_b)
        PlacementApplication.objects.create(student=s_b, job_offer=offer_b, status=PlacementApplication.APPLIED)

        m_a = DashboardAnalyticsService.placement_metrics(self.hr_a)
        self.assertEqual(m_a["open_offers"], 1)
        self.assertEqual(m_a["total_applications"], 2)
        m_b = DashboardAnalyticsService.placement_metrics(hr_b)
        self.assertEqual(m_b["open_offers"], 1)
        self.assertEqual(m_b["total_applications"], 1)

    def test_super_admin_global_and_narrow(self):
        m = DashboardAnalyticsService.placement_metrics(self.super)
        self.assertTrue(m["all_branches"])
        m_narrow = DashboardAnalyticsService.placement_metrics(self.super, branch_id=str(self.branch_a.pk))
        self.assertEqual(m_narrow["branch_id"], str(self.branch_a.pk))

    def test_hr_other_branch_cannot_narrow_to_branch_a(self):
        hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        m = DashboardAnalyticsService.placement_metrics(hr_b, branch_id=str(self.branch_a.pk))
        # cannot widen: pinned to own branch
        self.assertEqual(m["branch_id"], str(self.branch_b.pk))
        self.assertEqual(m["open_offers"], 0)

    def test_unauthorized_role_denied(self):
        teacher = make_user("t", Role.TEACHER, branch=self.branch_a)
        with self.assertRaises(PermissionDeniedError):
            DashboardAnalyticsService.placement_metrics(teacher)
        student = make_student("sx", self.branch_a, reg_no="RX")
        with self.assertRaises(PermissionDeniedError):
            DashboardAnalyticsService.placement_metrics(student.user)


class PlacementAnalyticsAPITests(APITestCase):
    def setUp(self):
        self.branch = make_branch("BRA")
        self.hr = make_user("hr", Role.HR, branch=self.branch)

    def test_analytics_endpoint(self):
        self.client.force_authenticate(self.hr)
        res = self.client.get("/api/v1/placements/analytics/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        self.assertIn("open_offers", data)

    def test_analytics_requires_manager(self):
        teacher = make_user("t", Role.TEACHER, branch=self.branch)
        self.client.force_authenticate(teacher)
        res = self.client.get("/api/v1/placements/analytics/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)



from placements.tests.utils import as_results, unwrap_data

