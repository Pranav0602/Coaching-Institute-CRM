"""Eligibility matching tests."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import Role
from academics.models import CourseEnrolment
from placements.models import JobOffer, PlacementProfile
from placements.services import PlacementService
from placements.tests.helpers import (
    base_offer, enrol, make_batch, make_branch, make_course, make_student, make_user, mark_attendance,
)


class EligibilityTests(TestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course_a = make_course("CA", "Course A")
        self.course_b = make_course("CB", "Course B")
        self.batch_a = make_batch(self.branch_a, self.course_a, code="BA")
        self.batch_b = make_batch(self.branch_b, self.course_b, code="BB")
        self.hr = make_user("hr", Role.HR, branch=self.branch_a)

        self.student = make_student("s1", self.branch_a, reg_no="R1", batch=self.batch_a, course=self.course_a)
        enrol(self.student, self.course_a, self.batch_a)

    def _offer(self, **kwargs):
        return base_offer(self.hr, branch=self.branch_a, **kwargs)

    # ------------------------------------------------------- status
    def test_open_status_required(self):
        for st in ("DRAFT", "CLOSED", "COMPLETED", "CANCELLED"):
            offer = self._offer(status=st)
            self.assertFalse(PlacementService.student_eligible(offer, self.student), st)
        offer = self._offer(status="OPEN")
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    def test_soft_deleted_offer_not_eligible(self):
        offer = self._offer()
        offer.soft_delete()
        self.assertFalse(PlacementService.student_eligible(offer, self.student))

    # ------------------------------------------------------- branch
    def test_branch_match(self):
        offer = self._offer()
        self.assertTrue(PlacementService.student_eligible(offer, self.student))
        # offer in another branch is not eligible for this student
        super = make_user("super", Role.SUPER_ADMIN, branch=self.branch_a)
        offer_b = PlacementService.create_offer(super, {
            "company_name": "X", "job_title": "Y", "status": "OPEN", "branch": self.branch_b,
        })
        self.assertFalse(PlacementService.student_eligible(offer_b, self.student))

    def test_institute_wide_offer_matches_any_branch(self):
        # super admin creates institute-wide
        super = make_user("super", Role.SUPER_ADMIN, branch=self.branch_a)
        offer = PlacementService.create_offer(super, {
            "company_name": "X", "job_title": "Y", "status": "OPEN", "branch": None,
        })
        self.assertTrue(PlacementService.student_eligible(offer, self.student))
        student_b = make_student("s2", self.branch_b, reg_no="R2", batch=self.batch_b, course=self.course_b)
        self.assertTrue(PlacementService.student_eligible(offer, student_b))

    # ------------------------------------------------------- targeting
    def test_target_course_match(self):
        offer = self._offer(target_courses=[str(self.course_a.pk)])
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    def test_target_course_mismatch(self):
        offer = self._offer(target_courses=[str(self.course_b.pk)])
        self.assertFalse(PlacementService.student_eligible(offer, self.student))

    def test_target_batch_match(self):
        offer = self._offer(target_batches=[str(self.batch_a.pk)])
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    def test_target_batch_mismatch(self):
        # target a batch in the same branch the student isn't in
        other_batch = make_batch(self.branch_a, self.course_a, code="BA2")
        offer = self._offer(target_batches=[str(other_batch.pk)])
        self.assertFalse(PlacementService.student_eligible(offer, self.student))

    def test_no_targets_matches_any_in_branch(self):
        offer = self._offer()
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    def test_enrolled_or_completed_course_counts(self):
        # Student not directly on profile course but has a COMPLETED enrolment in target course.
        student = make_student("s3", self.branch_a, reg_no="R3", batch=self.batch_a, course=None)
        CourseEnrolment.objects.create(
            student=student.user, course=self.course_b, batch=self.batch_a,
            status=CourseEnrolment.STATUS_COMPLETED,
        )
        batch_b_in_a = make_batch(self.branch_a, self.course_b, code="BA2")
        # target course B; student has completed it
        offer = self._offer(target_courses=[str(self.course_b.pk)])
        self.assertTrue(PlacementService.student_eligible(offer, student))

    def test_dropped_enrolment_does_not_count(self):
        student = make_student("s4", self.branch_a, reg_no="R4", batch=self.batch_a, course=None)
        CourseEnrolment.objects.create(
            student=student.user, course=self.course_b, batch=self.batch_a,
            status=CourseEnrolment.STATUS_DROPPED,
        )
        offer = self._offer(target_courses=[str(self.course_b.pk)])
        self.assertFalse(PlacementService.student_eligible(offer, student))

    # ------------------------------------------------------- attendance
    def test_min_attendance_rule(self):
        offer = self._offer(min_attendance_pct=75)
        # no attendance recorded -> not eligible
        self.assertFalse(PlacementService.student_eligible(offer, self.student))
        mark_attendance(self.student.user, self.batch_a, total=10, present=8)  # 80%
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    def test_min_attendance_below_threshold(self):
        mark_attendance(self.student.user, self.batch_a, total=10, present=5)  # 50%
        offer = self._offer(min_attendance_pct=75)
        self.assertFalse(PlacementService.student_eligible(offer, self.student))
        self.assertEqual(PlacementService.attendance_percentage(self.student.user), 50.0)

    def test_no_min_attendance_rule_means_attendance_not_checked(self):
        mark_attendance(self.student.user, self.batch_a, total=10, present=0)
        offer = self._offer()
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    # ------------------------------------------------------- eligible flag
    def test_is_placement_eligible_false_blocks(self):
        profile = PlacementService.get_placement_profile(self.student, create=True)
        profile.is_placement_eligible = False
        profile.save()
        offer = self._offer()
        self.assertFalse(PlacementService.student_eligible(offer, self.student))

    def test_default_eligible_when_no_profile(self):
        offer = self._offer()
        self.assertTrue(PlacementService.student_eligible(offer, self.student))

    # ------------------------------------------------------- eligible students list
    def test_eligible_student_list(self):
        offer = self._offer(target_courses=[str(self.course_a.pk)])
        students = PlacementService.eligible_student_list(self.hr, offer)
        regs = {s.reg_no for s in students}
        self.assertIn("R1", regs)

    def test_eligible_offers_for_student_actor(self):
        self._offer(target_courses=[str(self.course_a.pk)])
        self._offer(target_courses=[str(self.course_b.pk)])  # not matching
        self._offer(status="DRAFT")  # not open
        offers = PlacementService.eligible_offers_for_student(self.student.user)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].company_name, "Acme Corp")



