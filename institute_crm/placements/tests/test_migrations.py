"""Migration + model sanity tests for the placements app and HR role."""
from django.apps import apps
from django.test import TestCase

from accounts.models import Role
from placements.models import JobOffer, PlacementAlert, PlacementApplication, PlacementProfile


class HRRoleMigrationTests(TestCase):
    def test_hr_role_in_choices(self):
        codes = {code for code, _label in Role.ROLE_CHOICES}
        self.assertIn(Role.HR, codes)
        self.assertEqual(Role.HR, "HR")

    def test_hr_role_row_exists(self):
        role = Role.objects.filter(code="HR").first()
        self.assertIsNotNone(role, "HR role row must be seeded by migration")
        self.assertEqual(role.name, "Human Resources")

    def test_hr_is_not_admin_role(self):
        self.assertNotIn(Role.HR, Role.ADMIN_ROLES)

    def test_hr_in_staff_roles(self):
        from accounts.services.user_service import UserService

        self.assertIn(Role.HR, UserService.STAFF_ROLES)

    def test_is_hr_permission_class(self):
        from accounts.permissions import IsHR

        self.assertTrue(hasattr(IsHR, "has_permission"))


class PlacementModelTests(TestCase):
    def test_app_registered(self):
        self.assertTrue(apps.is_installed("placements"))

    def test_models_use_basemodel(self):
        for model in (JobOffer, PlacementProfile, PlacementApplication, PlacementAlert):
            field_names = {f.name for f in model._meta.get_fields()}
            self.assertIn("is_deleted", field_names, model.__name__)
            self.assertIn("version", field_names, model.__name__)
            self.assertIn("created_at", field_names, model.__name__)
            self.assertTrue(hasattr(model, "soft_delete"))

    def test_joboffer_choices(self):
        job_types = {c for c, _ in JobOffer.JOB_TYPE_CHOICES}
        self.assertEqual(job_types, {"FULL_TIME", "INTERNSHIP", "APPRENTICESHIP"})
        work_modes = {c for c, _ in JobOffer.WORK_MODE_CHOICES}
        self.assertEqual(work_modes, {"ONSITE", "HYBRID", "REMOTE"})
        statuses = {c for c, _ in JobOffer.STATUS_CHOICES}
        self.assertEqual(statuses, {"DRAFT", "OPEN", "CLOSED", "COMPLETED", "CANCELLED"})

    def test_application_status_choices(self):
        statuses = {c for c, _ in PlacementApplication.STATUS_CHOICES}
        self.assertEqual(
            statuses,
            {"INTERESTED", "APPLIED", "SHORTLISTED", "INTERVIEW_SCHEDULED", "SELECTED",
             "OFFER_ACCEPTED", "REJECTED", "WITHDRAWN"},
        )

    def test_placement_status_choices(self):
        statuses = {c for c, _ in PlacementProfile.PLACEMENT_STATUS_CHOICES}
        self.assertEqual(statuses, {"SEEKING", "INTERVIEWING", "PLACED", "NOT_INTERESTED", "OPTED_OUT"})



