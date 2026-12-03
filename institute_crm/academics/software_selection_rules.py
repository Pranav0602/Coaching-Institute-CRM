"""
Canonical software-selection rules for checkbox-based course configuration.

Pure data + helpers, no Django imports, so this module is safe to import from
serializers, services, seed commands *and* data migrations. The rules are data,
never keyed on hardcoded course codes at runtime; the codes below are only the
identifiers of the seeded Shivajinagar catalogue rows that get pre-populated.

Canonical software / domain labels are the strings stored in
``Course.software_options`` / ``Course.domain_options`` and echoed verbatim into
``CourseEnrolment.softwares``. Matching is case-sensitive after trimming.
"""

# ---------------------------------------------------------------- Civil CAD
# Checkbox pool from the largest Civil course, DBIM (5D BIM) - Course #24.
# NOTE: the source PDF writes "MSP/Primavera"; we keep Microsoft Project (MSP)
# and Primavera as two cleanly selectable distinct items so that courses like
# PDCC - Any Six can pick 6 distinct entries.
CIVIL_SOFTWARE_POOL = [
    "AutoCAD",
    "Master Revit",
    "Microsoft Project (MSP)",
    "Primavera",
    "Estimation & Costing",
    "Navisworks",
    "BIM 360 (Design)",
]

# ------------------------------------------------------------ Electrical CAD
# Checkbox pool from the largest named-software Electrical course,
# BIM Professional for Electrical Design - Course #12.
ELECTRICAL_SOFTWARE_POOL = [
    "AutoCAD",
    "AutoCAD Electrical",
    "Revit MEP",
    "Navisworks",
    "BIM 360 (Design)",
]

# ---------------------------------------------------------- Mechanical CAD/CAM/CAE
# Software pool from the Mechanical PDF items 1-10.
MECHANICAL_SOFTWARE_POOL = [
    "AutoCAD",
    "CATIA",
    "Solid Works",
    "UG-NX (Unigraphics)",
    "Creo",
    "Inventor",
    "Solid Edge",
    "ANSYS - Workbench",
    "ANSYS - CFD",
]

# Domain pool from the Mechanical PDF domains (items 20-23).
MECHANICAL_DOMAIN_POOL = [
    "Plastic Product Design",
    "Car Interior Design",
    "BIW Fixture Design",
    "Tool Design",
]

# Included (non-software) modules treated as mandatory for Mechanical PGD courses.
GD_AND_T = "GD&T"
CORPORATE_COMMUNICATION = "Corporate Communication + Technical"
LIVE_PROJECTS_INTERNSHIP = "Live Projects & Internship"

# ------------------------------------------------------- field of engineering
FIELD_CIVIL = "Civil CAD"
FIELD_ELECTRICAL = "Electrical CAD"
FIELD_MECHANICAL = "Mechanical CAD/CAM/CAE"

#: Minimum duration for checkbox selection to be offered.
MIN_DURATION_MONTHS_FOR_SELECTION = 3

CIVIL_IBCC_FIXED = ["AutoCAD", "Master Revit (Architecture + Structure + MEP)"]
CIVIL_BIM_FIXED = ["AutoCAD", "Master Revit", "Navisworks", "BIM 360 (Design)"]
ELECTRICAL_BIM_FIXED = [
    "AutoCAD", "AutoCAD Electrical", "Revit MEP", "Navisworks", "BIM 360 (Design)",
]
DBIM_5D_FIXED = list(CIVIL_SOFTWARE_POOL)


def _rule(
    *,
    software_options=None,
    mandatory_softwares=None,
    selectable_software_count=None,
    domain_options=None,
    mandatory_domains=None,
    selectable_domain_count=None,
):
    return {
        "software_options": list(software_options or []),
        "mandatory_softwares": list(mandatory_softwares or []),
        "selectable_software_count": selectable_software_count,
        "domain_options": list(domain_options or []),
        "mandatory_domains": list(mandatory_domains or []),
        "selectable_domain_count": selectable_domain_count,
    }


#: Per-course software-selection rules keyed by seeded ``Course.code``.
#: Only courses with ``duration_months >= 3`` are configured; everything else
#: keeps legacy free-form ``list[str]`` softwares.
COURSE_SOFTWARE_RULES = {
    # ============================================ A. Civil CAD =============
    # 1. Certified Courses in Civil CAD - AutoCAD + Any Two (3 months)
    "CIVIL-18-CERTIFIED-COURSES-IN-CIVIL-CAD-AUTOCAD-AN": _rule(
        software_options=CIVIL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=2,
    ),
    # 2. Industrial Based Crash Course (IBCC) (4 months) - fixed
    "CIVIL-19-INDUSTRIAL-BASED-CRASH-COURSE-IBCC": _rule(
        software_options=CIVIL_IBCC_FIXED,
        mandatory_softwares=CIVIL_IBCC_FIXED,
        selectable_software_count=None,
    ),
    # 3. Professional Diploma in Civil CAD (PDCC) - Any Five (6 months)
    "CIVIL-20-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN": _rule(
        software_options=CIVIL_SOFTWARE_POOL,
        selectable_software_count=5,
    ),
    # 4. Professional Diploma in Civil CAD (PDCC) - Any Six (7 months)
    "CIVIL-21-PROFESSIONAL-DIPLOMA-IN-CIVIL-CAD-PDCC-AN": _rule(
        software_options=CIVIL_SOFTWARE_POOL,
        selectable_software_count=6,
    ),
    # 5. Diploma in BIM Professional (DBIM) - 3D BIM (7 months) - fixed
    "CIVIL-22-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-3D-BIM": _rule(
        software_options=CIVIL_BIM_FIXED,
        mandatory_softwares=CIVIL_BIM_FIXED,
        selectable_software_count=None,
    ),
    # 6. Diploma in BIM Professional (DBIM) - 4D BIM (8 months)
    #    mandatory + choose Microsoft Project (MSP) and/or Primavera (1 of 2).
    "CIVIL-23-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-4D-BIM": _rule(
        software_options=CIVIL_SOFTWARE_POOL,
        mandatory_softwares=CIVIL_BIM_FIXED,
        selectable_software_count=1,
    ),
    # 7. Diploma in BIM Professional (DBIM) - 5D BIM (10 months) - all items
    "CIVIL-24-DIPLOMA-IN-BIM-PROFESSIONAL-DBIM-5D-BIM": _rule(
        software_options=DBIM_5D_FIXED,
        mandatory_softwares=DBIM_5D_FIXED,
        selectable_software_count=None,
    ),

    # ========================================= B. Electrical CAD ===========
    # 1. DEDN - AutoCAD + Any Two (3 months)
    "ELEC-10-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-": _rule(
        software_options=ELECTRICAL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=2,
    ),
    # 2. DEDN - AutoCAD + Any Three (4 months)
    "ELEC-11-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-": _rule(
        software_options=ELECTRICAL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=3,
    ),
    # 3. DEDN - AutoCAD + Any Four (4 months)
    "ELEC-12-DIPLOMA-IN-ELECTRICAL-DESIGN-DEDN-AUTOCAD-": _rule(
        software_options=ELECTRICAL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=4,
    ),
    # 4. BIM Professional for Electrical Design (4 months) - fixed
    "ELEC-13-BIM-PROFESSIONAL-FOR-ELECTRICAL-DESIGN": _rule(
        software_options=ELECTRICAL_BIM_FIXED,
        mandatory_softwares=ELECTRICAL_BIM_FIXED,
        selectable_software_count=None,
    ),
    # ========================================= C. Mechanical CAD/CAM/CAE ===
    # 1. DCAD - ACAD + Any 2 Software (3 months)
    "MECH-13-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-2-SOF": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=2,
    ),
    # 2. DCAD - Any 3 Software (4 months)
    "MECH-14-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ANY-3-SOFTWARE": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        selectable_software_count=3,
    ),
    # 3. DCAD - ACAD + Any 3 Software (4 months)
    "MECH-15-DIPLOMA-IN-CAD-CAM-CAE-DCAD-ACAD-ANY-3-SOF": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        mandatory_softwares=["AutoCAD"],
        selectable_software_count=3,
    ),
    # 4. MCAD - Any 5 Software (6 months)
    "MECH-16-MASTER-DIPLOMA-IN-CAD-CAM-CAE-MCAD-ANY-5-S": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        selectable_software_count=5,
    ),
    # 5. PGDAPD (6 months): choose 5 software + 1 domain + GD&T included
    "MECH-17-POST-GRADUATE-DIPLOMA-IN-AUTOMOTIVE-PRODUC": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        selectable_software_count=5,
        mandatory_softwares=[GD_AND_T],
        domain_options=MECHANICAL_DOMAIN_POOL,
        selectable_domain_count=1,
    ),
    # 6. PGDPDM (8 months): choose 6 software + 2 domains + included modules
    "MECH-18-POST-GRADUATE-DIPLOMA-IN-PRODUCT-DESIGN-MA": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        selectable_software_count=6,
        mandatory_softwares=[GD_AND_T, CORPORATE_COMMUNICATION],
        domain_options=MECHANICAL_DOMAIN_POOL,
        selectable_domain_count=2,
    ),
    # 7. PGDIMD (12 months): choose 6 software + 3 domains + included modules
    "MECH-19-POST-GRADUATE-DIPLOMA-IN-INDUSTRIAL-MECHAN": _rule(
        software_options=MECHANICAL_SOFTWARE_POOL,
        selectable_software_count=6,
        mandatory_softwares=[GD_AND_T, CORPORATE_COMMUNICATION, LIVE_PROJECTS_INTERNSHIP],
        domain_options=MECHANICAL_DOMAIN_POOL,
        selectable_domain_count=3,
    ),
    # 8. Domain specialization courses (3 months) - fixed to their domain.
    "MECH-20-PLASTIC-PRODUCT-DESIGN": _rule(
        domain_options=[MECHANICAL_DOMAIN_POOL[0]],
        mandatory_domains=[MECHANICAL_DOMAIN_POOL[0]],
    ),
    "MECH-21-CAR-INTERIOR-DESIGN": _rule(
        domain_options=[MECHANICAL_DOMAIN_POOL[1]],
        mandatory_domains=[MECHANICAL_DOMAIN_POOL[1]],
    ),
    "MECH-22-BIW-FIXTURE-DESIGN": _rule(
        domain_options=[MECHANICAL_DOMAIN_POOL[2]],
        mandatory_domains=[MECHANICAL_DOMAIN_POOL[2]],
    ),
    "MECH-23-TOOL-DESIGN": _rule(
        domain_options=[MECHANICAL_DOMAIN_POOL[3]],
        mandatory_domains=[MECHANICAL_DOMAIN_POOL[3]],
    ),
}

def rule_for_code(code):
    """Return a copy of the software-selection rule for a course code, or None."""
    rule = COURSE_SOFTWARE_RULES.get((code or "").strip())
    if rule is None:
        return None
    return {key: list(value) if isinstance(value, list) else value for key, value in rule.items()}
