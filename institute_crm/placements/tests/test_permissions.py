"""Permissions + branch scoping tests for placements."""
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role
from placements.models import JobOffer, PlacementApplication
from placements.tests.helpers import (
    base_offer, enrol, make_batch, make_branch, make_course, make_role, make_student, make_user,
)

OFFERS_URL = "/api/v1/placements/job-offers/"


def offer_payload(**kwargs):
    return {
        "company_name": "Acme",
        "job_title": "Engineer",
        "job_type": "FULL_TIME",
        "status": "OPEN",
        **kwargs,
    }


class JobOfferPermissionTests(APITestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA")
        self.batch_b = make_batch(self.branch_b, self.course, code="BB")

        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)
        self.hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        self.admin_a = make_user("admin_a", Role.BRANCH_ADMIN, branch=self.branch_a)
        self.super = make_user("super", Role.SUPER_ADMIN, branch=self.branch_a)
        self.teacher = make_user("teacher", Role.TEACHER, branch=self.branch_a)
        self.accountant = make_user("acct", Role.ACCOUNTANT, branch=self.branch_a)
        self.student_user = make_user("stud", Role.STUDENT, branch=self.branch_a)

    # ------------------------------------------------------- unauthenticated
    def test_unauthenticated_cannot_create_offer(self):
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_unauthenticated_cannot_list_offers(self):
        res = self.client.get(OFFERS_URL)
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    # ------------------------------------------------------- role gating
    def test_student_cannot_create_offer(self):
        self.client.force_authenticate(self.student_user)
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_teacher_cannot_create_offer(self):
        self.client.force_authenticate(self.teacher)
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_accountant_cannot_create_offer(self):
        self.client.force_authenticate(self.accountant)
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_can_create_offer_in_own_branch(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        offer = JobOffer.objects.get(pk=res.data["id"])
        self.assertEqual(offer.branch_id, self.branch_a.pk)
        self.assertEqual(offer.created_by_id, self.hr_a.pk)

    def test_branch_admin_can_create_offer(self):
        self.client.force_authenticate(self.admin_a)
        res = self.client.post(OFFERS_URL, offer_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_super_admin_can_create_institute_wide_offer(self):
        self.client.force_authenticate(self.super)
        res = self.client.post(OFFERS_URL, offer_payload(branch=None), format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        offer = JobOffer.objects.get(pk=res.data["id"])
        self.assertIsNone(offer.branch_id)

    # ------------------------------------------------------- branch scoping
    def test_hr_cannot_create_offer_for_other_branch(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(OFFERS_URL, offer_payload(branch=str(self.branch_b.pk)), format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_cannot_create_institute_wide_offer(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(OFFERS_URL, offer_payload(branch=None), format="json")
        # A branch-scoped HR can never create an institute-wide offer: either it
        # is rejected, or it is pinned to the caller's own branch.
        if res.status_code == status.HTTP_201_CREATED:
            offer = JobOffer.objects.get(pk=res.data["id"])
            self.assertIsNotNone(offer.branch_id)
            self.assertEqual(offer.branch_id, self.branch_a.pk)
        else:
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_cannot_target_other_branch_batch(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(
            OFFERS_URL, offer_payload(target_batches=[str(self.batch_b.pk)]), format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_cannot_edit_other_branch_offer(self):
        offer = base_offer(self.hr_b, branch=self.branch_b)
        self.client.force_authenticate(self.hr_a)
        res = self.client.patch(f"{OFFERS_URL}{offer.pk}/", {"job_title": "Hacked"}, format="json")
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        offer.refresh_from_db()
        self.assertNotEqual(offer.job_title, "Hacked")

    def test_hr_cannot_see_other_branch_offer(self):
        offer = base_offer(self.hr_b, branch=self.branch_b)
        self.client.force_authenticate(self.hr_a)
        res = self.client.get(f"{OFFERS_URL}{offer.pk}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_hr_cannot_delete_other_branch_offer(self):
        offer = base_offer(self.hr_b, branch=self.branch_b)
        self.client.force_authenticate(self.hr_a)
        res = self.client.delete(f"{OFFERS_URL}{offer.pk}/")
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        offer.refresh_from_db()
        self.assertFalse(offer.is_deleted)

    def test_hr_branch_listing_excludes_other_branch(self):
        base_offer(self.hr_a, branch=self.branch_a)
        base_offer(self.hr_b, branch=self.branch_b)
        self.client.force_authenticate(self.hr_a)
        res = self.client.get(OFFERS_URL)
        data = unwrap_data(res)
        results = as_results(data)
        branches = {r["branch"] for r in results}
        self.assertNotIn(str(self.branch_b.pk), {str(b) for b in branches})

    def test_super_admin_cannot_create_offer_reference_other_branch_batch_for_hr(self):
        # super admin is global - allowed
        self.client.force_authenticate(self.super)
        res = self.client.post(OFFERS_URL, offer_payload(target_batches=[str(self.batch_b.pk)]), format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    # ------------------------------------------------------- soft delete
    def test_destroy_soft_deletes_offer(self):
        offer = base_offer(self.hr_a, branch=self.branch_a)
        self.client.force_authenticate(self.hr_a)
        res = self.client.delete(f"{OFFERS_URL}{offer.pk}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        offer.refresh_from_db()
        self.assertTrue(offer.is_deleted)
        # still in DB, just hidden
        self.assertTrue(JobOffer.objects.filter(pk=offer.pk).exists())


class ApplicationPermissionTests(APITestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA")
        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)
        self.hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        self.student = make_student("s1", self.branch_a, reg_no="R1", batch=self.batch_a, course=self.course)
        enrol(self.student, self.course, self.batch_a)
        self.offer = base_offer(self.hr_a, branch=self.branch_a, target_courses=[str(self.course.pk)])
        self.app = PlacementApplication.objects.create(
            student=self.student, job_offer=self.offer, status=PlacementApplication.APPLIED,
        )

    def test_hr_can_update_application_status(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "SHORTLISTED", "hr_notes": "good"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, PlacementApplication.SHORTLISTED)

    def test_hr_other_branch_cannot_update_application(self):
        self.client.force_authenticate(self.hr_b)
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "SHORTLISTED"}, format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, PlacementApplication.APPLIED)

    def test_student_cannot_modify_other_students_application(self):
        other = make_student("s2", self.branch_a, reg_no="R2", batch=self.batch_a, course=self.course)
        self.client.force_authenticate(other.user)
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "SELECTED"}, format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_405_METHOD_NOT_ALLOWED))
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, PlacementApplication.APPLIED)

    def test_unauthorized_role_cannot_update_application(self):
        teacher = make_user("t", Role.TEACHER, branch=self.branch_a)
        self.client.force_authenticate(teacher)
        res = self.client.patch(
            f"/api/v1/placements/applications/{self.app.pk}/status/",
            {"status": "SELECTED"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_applicants_list_scoped(self):
        self.client.force_authenticate(self.hr_b)
        res = self.client.get(f"{OFFERS_URL}{self.offer.pk}/applicants/")
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))


class PlacementStatusPermissionTests(APITestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA")
        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)
        self.hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        self.student = make_student("s1", self.branch_a, reg_no="R1", batch=self.batch_a)

    def test_hr_can_update_student_placement_status(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.patch(
            "/api/v1/placements/students/R1/placement-status/",
            {"placement_status": "PLACED", "placed_company": "Acme", "placed_package": "1200000"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        self.assertEqual(data["placement_status"], "PLACED")
        self.assertEqual(data["placed_company"], "Acme")

    def test_hr_cannot_update_other_branch_student(self):
        other = make_student("s2", self.branch_b, reg_no="R2")
        self.client.force_authenticate(self.hr_a)
        res = self.client.patch(
            f"/api/v1/placements/students/{other.reg_no}/placement-status/",
            {"placement_status": "PLACED"}, format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_hr_other_branch_cannot_update(self):
        self.client.force_authenticate(self.hr_b)
        res = self.client.patch(
            "/api/v1/placements/students/R1/placement-status/",
            {"placement_status": "PLACED"}, format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_student_cannot_update_own_via_staff_endpoint(self):
        self.client.force_authenticate(self.student.user)
        res = self.client.patch(
            "/api/v1/placements/students/R1/placement-status/",
            {"placement_status": "PLACED"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class HRStaffManagementTests(APITestCase):
    """SUPER_ADMIN / BRANCH_ADMIN can create/manage HR staff accounts."""

    def setUp(self):
        self.branch = make_branch("BRA")
        self.other = make_branch("BRB")
        self.hr_role = make_role(Role.HR, "Human Resources")
        self.admin = make_user("admin", Role.BRANCH_ADMIN, branch=self.branch)
        self.super = make_user("super", Role.SUPER_ADMIN, branch=self.branch)
        self.hr = make_user("hr", Role.HR, branch=self.branch)

    def test_branch_admin_can_create_hr(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/v1/accounts/users/", {
            "username": "newhr", "email": "newhr@x.com", "first_name": "H", "last_name": "R",
            "role": str(self.hr_role.pk), "password": "Str0ng!Passw0rd",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        from accounts.models import User
        u = User.objects.get(username="newhr")
        self.assertEqual(u.role_code, Role.HR)
        self.assertEqual(u.branch_id, self.branch.pk)

    def test_super_admin_can_create_hr(self):
        self.client.force_authenticate(self.super)
        res = self.client.post("/api/v1/accounts/users/", {
            "username": "newhr2", "email": "newhr2@x.com", "first_name": "H", "last_name": "R",
            "role": str(self.hr_role.pk), "branch": str(self.other.pk), "password": "Str0ng!Passw0rd",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_super_admin_can_create_branch_admin(self):
        branch_admin_role = make_role(Role.BRANCH_ADMIN, "Branch Admin")
        self.client.force_authenticate(self.super)
        res = self.client.post("/api/v1/accounts/users/", {
            "username": "newbadmin", "email": "newbadmin@x.com", "first_name": "B", "last_name": "A",
            "role": str(branch_admin_role.pk), "branch": str(self.other.pk), "password": "Str0ng!Passw0rd",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        from accounts.models import User
        u = User.objects.get(username="newbadmin")
        self.assertEqual(u.role_code, Role.BRANCH_ADMIN)
        self.assertEqual(u.branch_id, self.other.pk)

    def test_branch_admin_cannot_create_branch_admin(self):
        branch_admin_role = make_role(Role.BRANCH_ADMIN, "Branch Admin")
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/v1/accounts/users/", {
            "username": "peeradmin", "email": "peeradmin@x.com", "first_name": "P", "last_name": "A",
            "role": str(branch_admin_role.pk), "password": "Str0ng!Passw0rd",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.data)
        from accounts.models import User
        self.assertFalse(User.objects.filter(username="peeradmin").exists())

    def test_hr_in_staff_role_filtering(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get("/api/v1/accounts/users/", {"staff_only": "true"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = unwrap_data(res)
        results = as_results(data)
        codes = {u["role_code"] for u in results}
        self.assertIn(Role.HR, codes)

    def test_hr_cannot_create_users(self):
        self.client.force_authenticate(self.hr)
        res = self.client.post("/api/v1/accounts/users/", {
            "username": "x", "email": "x@x.com", "first_name": "X", "role": str(self.hr_role.pk),
            "password": "Str0ng!Passw0rd",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hr_cannot_delete_users(self):
        self.client.force_authenticate(self.hr)
        res = self.client.delete(f"/api/v1/accounts/users/{self.admin.pk}/")
        # HR is not an administrator; user deletion is admin-only (403, or 404
        # because the target is outside HR's read scope).
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_hr_read_scope_students_own_branch(self):
        s_in = make_student("in", self.branch, reg_no="IN1")
        make_student("out", self.other, reg_no="OUT1")
        self.client.force_authenticate(self.hr)
        res = self.client.get("/api/v1/profiles/students/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = unwrap_data(res)
        results = as_results(data)
        regs = {r["reg_no"] for r in results}
        self.assertIn("IN1", regs)
        self.assertNotIn("OUT1", regs)



from placements.tests.utils import as_results, unwrap_data


