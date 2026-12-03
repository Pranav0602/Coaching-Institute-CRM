# Backfill structured checkbox software-selection rules for seeded Civil,
# Electrical and Mechanical courses with duration_months >= 3.
#
# Idempotent and safe: ``Course.objects.filter(code=...).update(...)`` is a no-op
# for codes that are absent, and re-applies the same canonical values for codes
# that are present. Courses without a rule are untouched (safe defaults from
# migration 0008 remain). Forward-only.

from django.db import migrations

from academics.software_selection_rules import COURSE_SOFTWARE_RULES


def apply_rules(apps, schema_editor):
    Course = apps.get_model("academics", "Course")
    for code, rule in COURSE_SOFTWARE_RULES.items():
        Course.objects.filter(code=code).update(**rule)


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0008_course_domain_options_course_mandatory_domains_and_more"),
    ]

    operations = [
        migrations.RunPython(apply_rules, migrations.RunPython.noop),
    ]
