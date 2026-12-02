"""
Add the ``HR`` (Human Resources) role.

Adds ``HR`` to ``Role.ROLE_CHOICES`` and ensures a ``Role`` row with code ``HR`` /
name "Human Resources" exists. No user is auto-assigned; Super Admins / Branch Admins
create HR staff accounts. HR is a staff role (not a student/parent), branch-scoped
for placements work; it never implies finance editing or admin-only user deletion.
"""
from django.db import migrations, models


def ensure_hr_role(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    Role.objects.get_or_create(
        code="HR",
        defaults={
            "name": "Human Resources",
            "description": (
                "Placements & HR: manage job offers, review applicants, update hiring "
                "stages, mark students placed, and send placement alerts within branch scope."
            ),
        },
    )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_transition_admission_counselor_to_receptionist"),
    ]

    operations = [
        migrations.AlterField(
            model_name="role",
            name="code",
            field=models.CharField(
                choices=[
                    ("SUPER_ADMIN", "Super Admin"),
                    ("BRANCH_ADMIN", "Branch Admin"),
                    ("ADMISSION_COUNSELOR", "Admission Counselor"),
                    ("TEACHER", "Teacher"),
                    ("STUDENT", "Student"),
                    ("PARENT", "Parent"),
                    ("ACCOUNTANT", "Accountant"),
                    ("RECEPTIONIST", "Receptionist"),
                    ("HR", "Human Resources"),
                ],
                db_index=True,
                max_length=50,
                unique=True,
            ),
        ),
        migrations.RunPython(ensure_hr_role, noop),
    ]
