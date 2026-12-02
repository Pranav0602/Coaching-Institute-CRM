"""Batch-specific placement alerts + communications integration."""
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role
from communications.models import Notification
from placements.models import PlacementAlert
from placements.tests.helpers import base_offer, enrol, make_batch, make_branch, make_course, make_student, make_user

ALERTS_URL = "/api/v1/placements/alerts/send-batch/"


class BatchPlacementAlertTests(APITestCase):
    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA", name="Batch A")
        self.batch_b = make_batch(self.branch_b, self.course, code="BB", name="Batch B")

        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)
        self.student1 = make_student("s1", self.branch_a, reg_no="R1", batch=self.batch_a, course=self.course)
        self.student2 = make_student("s2", self.branch_a, reg_no="R2", batch=self.batch_a, course=self.course)
        enrol(self.student1, self.course, self.batch_a)
        enrol(self.student2, self.course, self.batch_a)

    def test_hr_can_send_alert_to_own_branch_batch(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)],
            "title": "New Job Offer",
            "message": "Acme is hiring!",
            "channel": "IN_APP",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        data = unwrap_data(res)
        self.assertEqual(data["recipient_count"], 2)
        self.assertEqual(len(data["batch_ids"]), 1)

        # students got in-app notifications
        self.assertEqual(Notification.objects.filter(batch=self.batch_a, title="New Job Offer").count(), 2)
        # history recorded
        alert = PlacementAlert.objects.get()
        self.assertEqual(alert.sent_by_id, self.hr_a.pk)
        self.assertEqual(alert.batches.count(), 1)
        self.assertEqual(len(alert.dispatches), 1)
        self.assertEqual(alert.dispatches[0]["batch_id"], str(self.batch_a.pk))
        self.assertEqual(alert.dispatches[0]["recipient_count"], 2)
        self.assertTrue(alert.campaign_ids)

    def test_hr_can_send_to_multiple_batches(self):
        batch_a2 = make_batch(self.branch_a, self.course, code="BA2", name="Batch A2")
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk), str(batch_a2.pk)],
            "title": "Alert", "message": "Hi",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        data = unwrap_data(res)
        self.assertEqual(len(data["batch_ids"]), 2)
        alert = PlacementAlert.objects.get()
        self.assertEqual(alert.batches.count(), 2)
        self.assertEqual(len(alert.dispatches), 2)

    def test_hr_cannot_send_to_other_branch_batch(self):
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_b.pk)], "title": "X", "message": "Y",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(PlacementAlert.objects.count(), 0)

    def test_unauthorized_role_cannot_send_alert(self):
        teacher = make_user("t", Role.TEACHER, branch=self.branch_a)
        self.client.force_authenticate(teacher)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)], "title": "X", "message": "Y",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_cannot_send_alert(self):
        self.client.force_authenticate(self.student1.user)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)], "title": "X", "message": "Y",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_alert_linked_to_job_offer(self):
        offer = base_offer(self.hr_a, branch=self.branch_a, target_batches=[str(self.batch_a.pk)])
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)],
            "title": "New offer", "message": "...",
            "job_offer_id": str(offer.pk),
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        alert = PlacementAlert.objects.get()
        self.assertEqual(alert.job_offer_id, offer.pk)

    def test_offer_send_alert_uses_target_batches(self):
        offer = base_offer(self.hr_a, branch=self.branch_a, target_batches=[str(self.batch_a.pk)])
        self.client.force_authenticate(self.hr_a)
        res = self.client.post(f"/api/v1/placements/job-offers/{offer.pk}/send-alert/", {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        alert = PlacementAlert.objects.get()
        self.assertEqual(alert.batches.count(), 1)
        self.assertEqual(alert.job_offer_id, offer.pk)

    def test_alert_history_listing(self):
        self.client.force_authenticate(self.hr_a)
        self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)], "title": "X", "message": "Y",
        }, format="json")
        res = self.client.get("/api/v1/placements/alerts/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 1)

    def test_cross_branch_hr_cannot_view_alerts(self):
        self.client.force_authenticate(self.hr_a)
        self.client.post(ALERTS_URL, {
            "batch_ids": [str(self.batch_a.pk)], "title": "X", "message": "Y",
        }, format="json")
        hr_b = make_user("hr_b", Role.HR, branch=self.branch_b)
        self.client.force_authenticate(hr_b)
        res = self.client.get("/api/v1/placements/alerts/")
        data = unwrap_data(res)
        results = as_results(data)
        self.assertEqual(len(results), 0)


class CommunicationServiceHRTests(APITestCase):
    """Role.HR is permitted to send batch notifications within branch scope."""

    def setUp(self):
        self.branch_a = make_branch("BRA")
        self.branch_b = make_branch("BRB")
        self.course = make_course()
        self.batch_a = make_batch(self.branch_a, self.course, code="BA")
        self.batch_b = make_batch(self.branch_b, self.course, code="BB")
        self.hr_a = make_user("hr_a", Role.HR, branch=self.branch_a)

    def test_hr_send_batch_notification_own_branch(self):
        from communications.services import CommunicationService

        result = CommunicationService.send_batch_notification(
            actor=self.hr_a, batch_id=self.batch_a.pk, title="T", message="M",
        )
        self.assertEqual(result["batch_id"], str(self.batch_a.pk))

    def test_hr_send_batch_notification_cross_branch_denied(self):
        from communications.services import CommunicationService
        from institute_crm.exceptions import PermissionDeniedError

        with self.assertRaises(PermissionDeniedError):
            CommunicationService.send_batch_notification(
                actor=self.hr_a, batch_id=self.batch_b.pk, title="T", message="M",
            )



from placements.tests.utils import as_results, unwrap_data

