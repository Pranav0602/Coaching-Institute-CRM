"""Structured checkbox software selection for 3+ month courses."""
from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AuditLog, Branch, Role, User
from academics.models import Batch, Course, CourseEnrolment
from academics.services.enrolment_service import EnrolmentService
from academics.services.software_selection import normalize_and_validate_softwares
from academics.software_selection_rules import (
    CIVIL_SOFTWARE_POOL,
    COURSE_SOFTWARE_RULES,
    ELECTRICAL_SOFTWARE_POOL,
    MECHANICAL_DOMAIN_POOL,
    MECHANICAL_SOFTWARE_POOL,
    rule_for_code,
)
from institute_crm.exceptions import ValidationFailed
from users_profiles.models import StudentProfile

CIVIL_POOL = CIVIL_SOFTWARE_POOL


def make_branch(code='A'):
    return Branch.objects.create(code=code, name=f'Branch {code}', city='X', address='A', phone='1', email=f'{code}@x.com')


class SoftwareSelectionRulesDataTests(TestCase):
    """Catalog/seed verification for the canonical pools and per-course rules."""

    def test_civil_pool_matches_requirement(self):
        self.assertEqual(
            CIVIL_SOFTWARE_POOL,
            ['AutoCAD', 'Master Revit', 'Microsoft Project (MSP)', 'Primavera',
             'Estimation & Costing', 'Navisworks', 'BIM 360 (Design)'],
        )

    def test_electrical_pool_matches_requirement(self):
        self.assertEqual(
            ELECTRICAL_SOFTWARE_POOL,
            ['AutoCAD', 'AutoCAD Electrical', 'Revit MEP', 'Navisworks', 'BIM 360 (Design)'],
        )

    def test_mechanical_pools_match_requirement(self):
        self.assertEqual(
            MECHANICAL_SOFTWARE_POOL,
            ['AutoCAD', 'CATIA', 'Solid Works', 'UG-NX (Unigraphics)', 'Creo',
             'Inventor', 'Solid Edge', 'ANSYS - Workbench', 'ANSYS - CFD'],
        )
        self.assertEqual(
            MECHANICAL_DOMAIN_POOL,
            ['Plastic Product Design', 'Car Interior Design', 'BIW Fixture Design', 'Tool Design'],
        )

    def test_all_configured_courses_are_three_plus_months_or_domain_fixed(self):
        # seeded multi-month Civil/Electrical/Mechanical courses
        expected = {
            'CIVIL-18-CERTIFIED-COURSES-IN-CIVIL-CAD-AUTOCAD-AN',
            'CIVIL-19-INDUSTRIAL-BASED-CRASH-COURSE-IBCC',
            'CIVIL-20-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN',
            'CIVIL-21-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN',
            'CIVIL-22-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-3D-BIM',
            'CIVIL-23-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-4D-BIM',
            'CIVIL-24-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-5D-BIM',
            'ELEC-10-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-',
            'ELEC-11-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-',
            'ELEC-12-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-',
            'ELEC-13-BIM-PROFESSIONAL-FOR-ELECTRICAL-DESIGN',
            'MECH-13-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-2-SOF',
            'MECH-14-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ANY-3-SOFTWARE',
            'MECH-15-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-3-SOF',
            'MECH-16-MASTER-DIPLOMA-IN-CAD-CAM-CAE-MCAD-ANY-5-S',
            'MECH-17-POST-GRADUATE-DIPLOMA-IN-AUTOMOTIVE-PRODUC',
            'MECH-18-POST-GRADUATE-DIPLOMA-IN-PRODUCT-DESIGN-MA',
            'MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN',
            'MECH-20-PLASTIC-PRODUCT-DESIGN',
            'MECH-21-CAR-INTERIOR-DESIGN',
            'MECH-22-BIW-FIXTURE-DESIGN',
            'MECH-23-TOOL-DESIGN',
        }
        self.assertEqual(set(COURSE_SOFTWARE_RULES.keys()), expected)

    def test_any_n_counts(self):
        checks = {
            'CIVIL-18-CERTIFIED-COURSES-IN-CIVIL-CAD-AUTOCAD-AN': 2,
            'CIVIL-20-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN': 5,
            'CIVIL-21-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN': 6,
            'ELEC-10-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-': 2,
            'ELEC-11-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-': 3,
            'ELEC-12-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-': 4,
            'MECH-13-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-2-SOF': 2,
            'MECH-14-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ANY-3-SOFTWARE': 3,
            'MECH-15-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-3-SOF': 3,
            'MECH-16-MASTER-DIPLOMA-IN-CAD-CAM-CAE-MCAD-ANY-5-S': 5,
            'MECH-17-POST-GRADUATE-DIPLOMA-IN-AUTOMOTIVE-PRODUC': 5,
            'MECH-18-POST-GRADUATE-DIPLOMA-IN-PRODUCT-DESIGN-MA': 6,
            'MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN': 6,
        }
        for code, count in checks.items():
            self.assertEqual(rule_for_code(code)['selectable_software_count'], count, code)

    def test_mandatory_softwares(self):
        self.assertEqual(rule_for_code('CIVIL-18-CERTIFIED-COURSES-IN-CIVIL-CAD-AUTOCAD-AN')['mandatory_softwares'], ['AutoCAD'])
        self.assertEqual(rule_for_code('ELEC-10-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-')['mandatory_softwares'], ['AutoCAD'])
        self.assertEqual(rule_for_code('MECH-13-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-2-SOF')['mandatory_softwares'], ['AutoCAD'])
        self.assertIn('GD&T', rule_for_code('MECH-17-POST-GRADUATE-DIPLOMA-IN-AUTOMOTIVE-PRODUC')['mandatory_softwares'])
        self.assertIn('Corporate Communication + Technical', rule_for_code('MECH-18-POST-GRADUATE-DIPLOMA-IN-PRODUCT-DESIGN-MA')['mandatory_softwares'])
        self.assertIn('Live Projects & Internship', rule_for_code('MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN')['mandatory_softwares'])

    def test_domain_counts(self):
        self.assertEqual(rule_for_code('MECH-17-POST-GRADUATE-DIPLOMA-IN-AUTOMOTIVE-PRODUC')['selectable_domain_count'], 1)
        self.assertEqual(rule_for_code('MECH-18-POST-GRADUATE-DIPLOMA-IN-PRODUCT-DESIGN-MA')['selectable_domain_count'], 2)
        self.assertEqual(rule_for_code('MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN')['selectable_domain_count'], 3)

    def test_fixed_domain_specialization(self):
        self.assertEqual(rule_for_code('MECH-20-PLASTIC-PRODUCT-DESIGN')['mandatory_domains'], ['Plastic Product Design'])
        self.assertEqual(rule_for_code('MECH-21-CAR-INTERIOR-DESIGN')['mandatory_domains'], ['Car Interior Design'])
        self.assertEqual(rule_for_code('MECH-22-BIW-FIXTURE-DESIGN')['mandatory_domains'], ['BIW Fixture Design'])
        self.assertEqual(rule_for_code('MECH-23-TOOL-DESIGN')['mandatory_domains'], ['Tool Design'])

    def test_seed_json_contains_rules(self):
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parent / 'data' / 'shivajinagar_fee_catalog.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        by_code = {c['code']: c for c in data['courses']}
        civil = by_code['CIVIL-20-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN']
        self.assertEqual(civil['selectable_software_count'], 5)
        self.assertEqual(civil['software_options'], CIVIL_SOFTWARE_POOL)
        mech = by_code['MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN']
        self.assertEqual(mech['selectable_domain_count'], 3)
        self.assertEqual(mech['domain_options'], MECHANICAL_DOMAIN_POOL)
        # short course unchanged
        short = by_code['MECH-AUTOCAD']
        self.assertEqual(short['software_options'], [])
        self.assertIsNone(short['selectable_software_count'])


class NormalizeValidateUnitTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(
            code='CIVIL-X', title='PDCC', total_fee=100, duration_months=6,
            field_of_engineering='Civil CAD',
            software_options=list(CIVIL_POOL), mandatory_softwares=['AutoCAD'],
            selectable_software_count=2,
        )

    def test_exact_count_required(self):
        # too few
        with self.assertRaises(ValidationFailed):
            normalize_and_validate_softwares(self.course, ['AutoCAD', 'Master Revit'])
        # too many
        with self.assertRaises(ValidationFailed):
            normalize_and_validate_softwares(self.course, ['AutoCAD', 'Master Revit', 'Navisworks', 'Primavera'])
        # exact
        out = normalize_and_validate_softwares(self.course, ['Master Revit', 'Navisworks'])
        self.assertEqual(out, ['AutoCAD', 'Master Revit', 'Navisworks'])

    def test_mandatory_auto_added_and_not_counted(self):
        out = normalize_and_validate_softwares(self.course, ['Master Revit', 'Navisworks'])
        self.assertIn('AutoCAD', out)
        # user did not need to submit AutoCAD
        self.assertEqual(len(out), 3)

    def test_invalid_option_rejected(self):
        with self.assertRaises(ValidationFailed):
            normalize_and_validate_softwares(self.course, ['AutoCAD', 'NotARealSoftware', 'Master Revit'])

    def test_dedupe_preserve_canonical(self):
        out = normalize_and_validate_softwares(self.course, ['Master Revit', 'Master Revit', 'Navisworks', ' AutoCAD '])
        self.assertEqual(out.count('Master Revit'), 1)
        self.assertEqual(out.count('AutoCAD'), 1)

    def test_legacy_course_no_checkbox(self):
        legacy = Course.objects.create(code='LEG', title='Legacy', total_fee=1, duration_months=1)
        out = normalize_and_validate_softwares(legacy, ['Anything', 'Whatever', 'Anything'])
        self.assertEqual(out, ['Anything', 'Whatever'])

    def test_domain_validation_independent(self):
        mech = Course.objects.create(
            code='MECH-X', title='PGDIMD', total_fee=100, duration_months=12,
            field_of_engineering='Mechanical CAD/CAM/CAE',
            software_options=list(MECHANICAL_SOFTWARE_POOL), selectable_software_count=6,
            mandatory_softwares=['GD&T', 'Corporate Communication + Technical', 'Live Projects & Internship'],
            domain_options=list(MECHANICAL_DOMAIN_POOL), selectable_domain_count=3,
        )
        sw = ['CATIA', 'Solid Works', 'UG-NX (Unigraphics)', 'Creo', 'Inventor', 'Solid Edge']
        doms = ['Plastic Product Design', 'Car Interior Design', 'BIW Fixture Design']
        out = normalize_and_validate_softwares(mech, sw, doms)
        self.assertEqual(len([s for s in out if s in MECHANICAL_SOFTWARE_POOL]), 6)
        self.assertEqual(len([s for s in out if s in MECHANICAL_DOMAIN_POOL]), 3)
        self.assertIn('GD&T', out)
        # too few domains
        with self.assertRaises(ValidationFailed):
            normalize_and_validate_softwares(mech, sw, ['Plastic Product Design'])
        # unknown domain
        with self.assertRaises(ValidationFailed):
            normalize_and_validate_softwares(mech, sw, ['Plastic Product Design', 'Car Interior Design', 'Nope'])


class EnrolmentIntegrationTests(TestCase):
    def setUp(self):
        self.branch = make_branch('A')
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
        self.admin_role = Role.objects.get_or_create(code=Role.SUPER_ADMIN, defaults={'name': 'Admin'})[0]
        self.student_role = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})[0]
        self.actor = User.objects.create_user(username='admin', password='pw', role=self.admin_role, branch=self.branch)
        self.student = User.objects.create_user(username='s', password='pw', role=self.student_role, branch=self.branch)

    def _enrol(self, **kw):
        data = {'student': self.student, 'course': self.course, 'batch': self.batch}
        data.update(kw)
        return EnrolmentService.enrol_student(actor=self.actor, data=data)

    def test_enrol_persists_combined_and_audits(self):
        e = self._enrol(softwares=['Master Revit', 'Navisworks'])
        self.assertEqual(e.softwares, ['AutoCAD', 'Master Revit', 'Navisworks'])
        log = AuditLog.objects.filter(model_name='CourseEnrolment', action='CREATE').order_by('-timestamp').first()
        self.assertIsNotNone(log)
        self.assertEqual(log.changes['softwares'], ['AutoCAD', 'Master Revit', 'Navisworks'])

    def test_enrol_too_few_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._enrol(softwares=['Master Revit'])

    def test_enrol_too_many_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._enrol(softwares=['Master Revit', 'Navisworks', 'Primavera'])

    def test_enrol_invalid_option_blocked(self):
        with self.assertRaises(ValidationFailed):
            self._enrol(softwares=['Master Revit', 'NotReal'])

    def test_update_enrolment_softwares(self):
        e = self._enrol(softwares=['Master Revit', 'Navisworks'])
        e = EnrolmentService.update_enrolment(
            actor=self.actor, enrolment=e, data={'softwares': ['Primavera', 'Estimation & Costing']},
        )
        self.assertEqual(e.softwares, ['AutoCAD', 'Primavera', 'Estimation & Costing'])
        log = AuditLog.objects.filter(model_name='CourseEnrolment', action='UPDATE').order_by('-timestamp').first()
        self.assertEqual(log.changes['softwares']['to'], ['AutoCAD', 'Primavera', 'Estimation & Costing'])

    def test_update_enrolment_invalid_rejected(self):
        e = self._enrol(softwares=['Master Revit', 'Navisworks'])
        with self.assertRaises(ValidationFailed):
            EnrolmentService.update_enrolment(actor=self.actor, enrolment=e, data={'softwares': ['Nope', 'Nope2', 'Nope3']})

    def test_edit_profile_enrolment_softwares(self):
        e = self._enrol(softwares=['Master Revit', 'Navisworks'])
        e = EnrolmentService.edit_profile_enrolment(
            actor=self.actor, enrolment=e, softwares=['Primavera', 'Estimation & Costing'], softwares_provided=True,
        )
        e.refresh_from_db()
        self.assertEqual(e.softwares, ['AutoCAD', 'Primavera', 'Estimation & Costing'])

    def test_edit_profile_enrolment_invalid_rejected(self):
        e = self._enrol(softwares=['Master Revit', 'Navisworks'])
        with self.assertRaises(ValidationFailed):
            EnrolmentService.edit_profile_enrolment(
                actor=self.actor, enrolment=e, softwares=['Master Revit'], softwares_provided=True,
            )


class SerializerCourseTests(TestCase):
    def test_course_serializer_exposes_fields(self):
        from academics.serializers import CourseSerializer
        c = Course.objects.create(
            code='CX', title='X', total_fee=1, duration_months=3,
            software_options=['AutoCAD'], mandatory_softwares=['AutoCAD'], selectable_software_count=1,
            domain_options=['Tool Design'], selectable_domain_count=1,
        )
        data = CourseSerializer(c).data
        for field in ('software_options', 'mandatory_softwares', 'selectable_software_count', 'domain_options', 'mandatory_domains', 'selectable_domain_count'):
            self.assertIn(field, data)
        self.assertEqual(data['software_options'], ['AutoCAD'])
        self.assertEqual(data['selectable_software_count'], 1)

    def test_course_admin_can_configure(self):
        from academics.services.course_service import CourseService
        branch = make_branch('Z')
        role = Role.objects.get_or_create(code=Role.SUPER_ADMIN, defaults={'name': 'Admin'})[0]
        actor = User.objects.create_user(username='a', password='pw', role=role, branch=branch)
        course = CourseService.create_course(
            actor=actor,
            data={'code': 'CNEW', 'title': 'New', 'total_fee': 100, 'duration_months': 3,
                  'software_options': ['AutoCAD', 'CATIA'], 'mandatory_softwares': ['AutoCAD'],
                  'selectable_software_count': 1},
        )
        self.assertEqual(course.software_options, ['AutoCAD', 'CATIA'])
        self.assertEqual(course.mandatory_softwares, ['AutoCAD'])
        self.assertEqual(course.selectable_software_count, 1)


class AdmissionFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.branch = make_branch('A')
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
        self.role = Role.objects.get_or_create(code=Role.RECEPTIONIST, defaults={'name': 'Receptionist'})[0]
        Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        self.actor = User.objects.create_user(username='rec', password='pw', role=self.role, branch=self.branch)
        self.client.force_authenticate(self.actor)

    def test_create_student_valid(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'Asha', 'last_name': 'P', 'email': 'asha@x.com',
            'course': str(self.course.id), 'batch': str(self.batch.id),
            'softwares': ['Master Revit', 'Navisworks'],
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        e = CourseEnrolment.objects.get(course=self.course)
        self.assertEqual(e.softwares, ['AutoCAD', 'Master Revit', 'Navisworks'])

    def test_create_student_too_few_blocked(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'Asha', 'last_name': 'P', 'email': 'asha2@x.com',
            'course': str(self.course.id), 'batch': str(self.batch.id),
            'softwares': ['Master Revit'],
        }, format='json')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertFalse(CourseEnrolment.objects.filter(course=self.course).exists())

    def test_create_student_invalid_option_blocked(self):
        res = self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'Asha', 'last_name': 'P', 'email': 'asha3@x.com',
            'course': str(self.course.id), 'batch': str(self.batch.id),
            'softwares': ['Master Revit', 'Nope'],
        }, format='json')
        self.assertEqual(res.status_code, 400, res.data)

    def test_edit_enrolment_endpoint_softwares(self):
        # create a valid enrolment
        self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'Asha', 'last_name': 'P', 'email': 'asha4@x.com',
            'course': str(self.course.id), 'batch': str(self.batch.id),
            'softwares': ['Master Revit', 'Navisworks'], 'reg_no': 'R-EDIT',
        }, format='json')
        e = CourseEnrolment.objects.get(course=self.course)
        res = self.client.post(
            f'/api/v1/profiles/students/R-EDIT/enrolments/{e.pk}/edit/',
            {'softwares': ['Primavera', 'Estimation & Costing']}, format='json',
        )
        self.assertEqual(res.status_code, 200, res.data)
        e.refresh_from_db()
        self.assertEqual(e.softwares, ['AutoCAD', 'Primavera', 'Estimation & Costing'])
        # profile reflects updated softwares
        self.assertIn('AutoCAD', res.data['softwares'])
        self.assertIn('Primavera', res.data['softwares'])

    def test_edit_enrolment_invalid_blocked(self):
        self.client.post('/api/v1/accounts/users/create-student/', {
            'first_name': 'Asha', 'last_name': 'P', 'email': 'asha5@x.com',
            'course': str(self.course.id), 'batch': str(self.batch.id),
            'softwares': ['Master Revit', 'Navisworks'], 'reg_no': 'R-EDIT2',
        }, format='json')
        e = CourseEnrolment.objects.get(course=self.course)
        res = self.client.post(
            f'/api/v1/profiles/students/R-EDIT2/enrolments/{e.pk}/edit/',
            {'softwares': ['Master Revit']}, format='json',
        )
        self.assertEqual(res.status_code, 400, res.data)
