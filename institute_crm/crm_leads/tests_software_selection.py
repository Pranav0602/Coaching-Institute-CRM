"""Lead conversion enforces checkbox software selection."""
from datetime import date, timedelta

from django.test import TestCase

from accounts.models import Branch, Role, User
from academics.models import Batch, Course, CourseEnrolment
from academics.software_selection_rules import CIVIL_SOFTWARE_POOL
from crm_leads.models import Lead
from crm_leads.services.lead_service import LeadService
from institute_crm.exceptions import ValidationFailed

CIVIL_POOL = CIVIL_SOFTWARE_POOL


class LeadConversionSoftwareTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(code='A', name='A', city='X', address='A', phone='1', email='a@x.com')
        self.course = Course.objects.create(
            code='CIVIL-18-CERTIFIED-COURSES-IN-CIVIL-CAD-AUTOCAD-AN',
            title='Certified Courses in Civil CAD - AutoCAD + Any Two',
            total_fee=30000, duration_months=3, field_of_engineering='Civil CAD',
            software_options=list(CIVIL_POOL), mandatory_softwares=['AutoCAD'], selectable_software_count=2,
        )
        self.batch = Batch.objects.create(
            course=self.course, branch=self.branch, code='C18-B1', name='B1',
            start_date=date.today(), end_date=date.today() + timedelta(days=90), max_capacity=40,
        )
        self.counselor_role = Role.objects.create(code=Role.ADMISSION_COUNSELOR, name='Counselor')
        Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        self.counselor = User.objects.create_user(username='c', password='pw', role=self.counselor_role, branch=self.branch)
        self.lead = Lead.objects.create(
            name='Lead Person', email='lead@x.com', phone='111', branch=self.branch,
            course=self.course, stage='Admission Pending', lead_owner=self.counselor,
        )

    def _convert(self, **kw):
        args = dict(
            lead_id=self.lead.id, course_id=self.course.id, batch_id=self.batch.id,
            agreed_fee=30000, created_by_user=self.counselor,
        )
        args.update(kw)
        return LeadService.convert_lead(**args)

    def test_valid_softwares_persisted(self):
        res = self._convert(softwares=['Master Revit', 'Navisworks'])
        e = CourseEnrolment.objects.get(course=self.course)
        self.assertEqual(e.softwares, ['AutoCAD', 'Master Revit', 'Navisworks'])
        self.assertIn('admission_number', res)

    def test_too_few_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._convert(softwares=['Master Revit'])
        self.assertFalse(CourseEnrolment.objects.filter(course=self.course).exists())

    def test_too_many_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._convert(softwares=['Master Revit', 'Navisworks', 'Primavera'])

    def test_invalid_option_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._convert(softwares=['Master Revit', 'Nope'])

    def test_legacy_when_not_submitted(self):
        # not submitting softwares on a checkbox course still... requires rules.
        # For a legacy (non-configured) course it works unchanged.
        legacy = Course.objects.create(code='LEG', title='L', total_fee=1, duration_months=1)
        b = Batch.objects.create(course=legacy, branch=self.branch, code='LEG-B', name='B', start_date=date.today(), end_date=date.today()+timedelta(days=30))
        self.lead.course = legacy
        self.lead.save()
        res = LeadService.convert_lead(
            lead_id=self.lead.id, course_id=legacy.id, batch_id=b.id, agreed_fee=1, created_by_user=self.counselor,
        )
        e = CourseEnrolment.objects.get(course=legacy)
        self.assertEqual(e.softwares, [])
