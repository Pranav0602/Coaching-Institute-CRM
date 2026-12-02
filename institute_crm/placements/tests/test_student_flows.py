"""Student apply / interested / withdraw flows + HR pipeline + placement profile."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role
from placements.models import JobOffer, PlacementApplication, PlacementProfile
from placements.services import PlacementService
from placements.tests.helpers import base_offer, enrol, make_batch, make_branch, make_course, make_student, make_user

OFFERS_URL = "/api/v1/placements/job-offers/"


class StudentFlowTests(APITestCase):
    def setUp(self):
        self.branch = make_branch("BRA")
        self.course = make_course()
        self.batch = make_batch(self.branch, self.course, code="BA")
        self.hr = make_user("hr", Role.HR, branch=self.branch)
        self.student = make_student("s1", self.branch, reg_no="R1", batch=self.batch, course=self.course)
        enrol(self.student, self.course, self.batch)
        self.offer = base_offer(self.hr, branch=self.branch, target_courses=[str(self.course.pk)])
        self.client.force_authenticate(self.student.user)

    # ------------------------------------------------------- interested
    def test_mark_interested(self):
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        app = PlacementApplication.objects.get(student=self.student, job_offer=self.offer)
        self.assertEqual(app.status, PlacementApplication.INTERESTED)

    def test_mark_interested_idempotent(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(PlacementApplication.objects.filter(student=self.student, job_offer=self.offer).count(), 1)

    def test_unmark_interested(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/unmark-interested/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            PlacementApplication.objects.filter(student=self.student, job_offer=self.offer, is_deleted=False).count(), 0
        )

    def test_interested_list(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        res = self.client.get(f"{OFFERS_URL}interested/")
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    # ------------------------------------------------------- apply
    def test_apply_to_eligible_open_offer(self):
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        app = PlacementApplication.objects.get(student=self.student, job_offer=self.offer)
        self.assertEqual(app.status, PlacementApplication.APPLIED)
        self.assertIsNotNone(app.applied_at)

    def test_apply_promotes_interested(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        app = PlacementApplication.objects.get(student=self.student, job_offer=self.offer)
        self.assertEqual(app.status, PlacementApplication.APPLIED)

    def test_cannot_apply_twice(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    def test_cannot_apply_to_not_open_offer(self):
        offer = base_offer(self.hr, branch=self.branch, status="CLOSED")
        res = self.client.post(f"{OFFERS_URL}{offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_apply_when_not_eligible(self):
        offer = base_offer(self.hr, branch=self.branch, target_courses=[str(make_course("ZZ").pk)])
        res = self.client.post(f"{OFFERS_URL}{offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_apply_past_deadline(self):
        offer = base_offer(
            self.hr, branch=self.branch,
            application_deadline=(timezone.now() - timedelta(days=1)).isoformat(),
        )
        res = self.client.post(f"{OFFERS_URL}{offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_apply_cross_branch_offer(self):
        other_branch = make_branch("BRB")
        other = make_user("hr2", Role.HR, branch=other_branch)
        offer = base_offer(other, branch=other_branch)
        res = self.client.post(f"{OFFERS_URL}{offer.pk}/apply/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_unique_student_offer_application(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        self.assertEqual(PlacementApplication.objects.filter(student=self.student, job_offer=self.offer).count(), 1)

    def test_applied_list(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        res = self.client.get(f"{OFFERS_URL}applied/")
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    # ------------------------------------------------------- withdraw
    def test_withdraw_application(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/apply/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/withdraw/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        app = PlacementApplication.objects.get(student=self.student, job_offer=self.offer)
        self.assertEqual(app.status, PlacementApplication.WITHDRAWN)

    def test_withdraw_interested(self):
        self.client.post(f"{OFFERS_URL}{self.offer.pk}/mark-interested/", {}, format="json")
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/withdraw/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_withdraw_missing_application(self):
        res = self.client.post(f"{OFFERS_URL}{self.offer.pk}/withdraw/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # ------------------------------------------------------- eligible list API
    def test_eligible_endpoint(self):
        res = self.client.get(f"{OFFERS_URL}eligible/")
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    def test_student_cannot_see_draft_offers(self):
        base_offer(self.hr, branch=self.branch, status="DRAFT")
        res = self.client.get(f"{OFFERS_URL}eligible/")
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)


class MyPlacementProfileTests(APITestCase):
    def setUp(self):
        self.branch = make_branch("BRA")
        self.student = make_student("s1", self.branch, reg_no="R1")
        self.client.force_authenticate(self.student.user)

    def test_get_creates_profile(self):
        res = self.client.get("/api/v1/placements/my-profile/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        self.assertEqual(data["placement_status"], "SEEKING")
        self.assertTrue(data["is_placement_eligible"])

    def test_update_own_profile(self):
        res = self.client.patch("/api/v1/placements/my-profile/", {
            "resume_url": "https://example.com/cv.pdf",
            "linkedin_url": "https://linkedin.com/in/x",
            "portfolio_url": "https://x.dev",
            "skills_summary": "Python, Django",
            "preferred_roles": ["Backend Engineer"],
            "preferred_locations": ["Pune", "Remote"],
            "is_placement_eligible": True,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        p = PlacementProfile.objects.get(student=self.student)
        self.assertEqual(p.resume_url, "https://example.com/cv.pdf")
        self.assertEqual(p.preferred_roles, ["Backend Engineer"])
        self.assertEqual(p.skills_summary, "Python, Django")

    def test_student_opt_out(self):
        res = self.client.patch("/api/v1/placements/my-profile/", {
            "placement_status": "OPTED_OUT", "is_placement_eligible": False,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        p = PlacementProfile.objects.get(student=self.student)
        self.assertEqual(p.placement_status, "OPTED_OUT")
        self.assertFalse(p.is_placement_eligible)

    def test_student_cannot_self_mark_placed(self):
        res = self.client.patch("/api/v1/placements/my-profile/", {
            "placement_status": "PLACED", "placed_company": "Acme",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_cannot_modify_other_student(self):
        other = make_student("s2", self.branch, reg_no="R2")
        res = self.client.patch(
            f"/api/v1/placements/students/{other.reg_no}/placement-status/",
            {"placement_status": "PLACED"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_my_summary(self):
        res = self.client.get("/api/v1/placements/my-summary/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        for key in ("placement_status", "eligible_offers_count", "interested_offers_count", "applied_offers_count",
                    "eligible_offers", "interested_offers", "applied_offers", "resume_url"):
            self.assertIn(key, data, key)


class HRPipelineTests(APITestCase):
    def setUp(self):
        self.branch = make_branch("BRA")
        self.course = make_course()
        self.batch = make_batch(self.branch, self.course, code="BA")
        self.hr = make_user("hr", Role.HR, branch=self.branch)
        self.student = make_student("s1", self.branch, reg_no="R1", batch=self.batch, course=self.course)
        enrol(self.student, self.course, self.batch)
        self.offer = base_offer(self.hr, branch=self.branch)
        self.app = PlacementApplication.objects.create(
            student=self.student, job_offer=self.offer, status=PlacementApplication.APPLIED,
        )
        self.client.force_authenticate(self.hr)

    def test_applicants_list(self):
        res = self.client.get(f"{OFFERS_URL}{self.offer.pk}/applicants/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["student_reg_no"], "R1")

    def test_applicants_filter_by_status(self):
        res = self.client.get(f"{OFFERS_URL}{self.offer.pk}/applicants/", {"status": "INTERESTED"})
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 0)

    def test_applicants_filter_by_batch(self):
        res = self.client.get(f"{OFFERS_URL}{self.offer.pk}/applicants/", {"batch_id": str(self.batch.pk)})
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    def test_eligible_students_count(self):
        res = self.client.get(f"{OFFERS_URL}{self.offer.pk}/eligible-students/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    def test_hr_update_application_status_and_interview(self):
        interview = (timezone.now() + timedelta(days=2)).isoformat()
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "INTERVIEW_SCHEDULED", "interview_date": interview, "hr_notes": "Round 1"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, PlacementApplication.INTERVIEW_SCHEDULED)
        self.assertIsNotNone(self.app.interview_date)
        self.assertEqual(self.app.hr_notes, "Round 1")

    def test_hr_mark_selected_marks_placed(self):
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "SELECTED"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        profile = PlacementProfile.objects.get(student=self.student)
        self.assertEqual(profile.placement_status, PlacementProfile.PLACED)
        self.assertEqual(profile.placed_company, "Acme Corp")
        self.assertIsNotNone(profile.placed_at)

    def test_invalid_application_status_rejected(self):
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "BOGUS"}, format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_400_BAD_REQUEST,))

    def test_placement_students_directory(self):
        res = self.client.get("/api/v1/placements/students/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        regs = {r["reg_no"] for r in (data if isinstance(data, list) else [])}
        self.assertIn("R1", regs)

    def test_placement_summary_endpoint(self):
        res = self.client.get("/api/v1/placements/students/R1/placement-summary/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        self.assertIn("placement_status", data)
        self.assertIn("eligible_offers_count", data)


class PlacementProfileSummaryTests(TestCase):
    def setUp(self):
        self.branch = make_branch("BRA")
        self.course = make_course()
        self.batch = make_batch(self.branch, self.course, code="BA")
        self.hr = make_user("hr", Role.HR, branch=self.branch)
        self.student = make_student("s1", self.branch, reg_no="R1", batch=self.batch, course=self.course)
        enrol(self.student, self.course, self.batch)

    def test_summary_counts_eligible_interested_applied(self):
        offer = base_offer(self.hr, branch=self.branch)
        PlacementService.mark_interested(self.student.user, offer.pk)
        self.student.refresh_from_db()
        # clear any cached prefetch/reverse caches
        self.student._prefetched_objects_cache = {}
        summary = PlacementService.placement_summary_for_student(self.student)
        # interested counts separately from applied
        self.assertEqual(summary["interested_offers_count"], 1)
        self.assertEqual(summary["applied_offers_count"], 0)

    def test_student_profile_api_includes_placement_summary(self):
        from rest_framework.test import APIClient

        client = APIClient()
        admin = make_user("admin", Role.SUPER_ADMIN, branch=self.branch)
        client.force_authenticate(admin)
        res = client.get(f"/api/v1/profiles/students/{self.student.reg_no}/")
        self.assertEqual(res.status_code, 200, res.data)
        data = unwrap_data(res)
        self.assertIn("placement_summary", data)
        self.assertIn("placement_status", data["placement_summary"])



from placements.tests.utils import as_results, unwrap_data

