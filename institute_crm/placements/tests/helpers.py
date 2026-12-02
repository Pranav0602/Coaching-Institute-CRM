"""Shared fixtures for placements tests."""
from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone

from accounts.models import Branch, Role, User
from academics.models import Batch, Course, CourseEnrolment, Lecture, Subject, Timetable
from users_profiles.models import StudentProfile


def make_role(code, name=None):
    return Role.objects.get_or_create(code=code, defaults={"name": name or code.title()})[0]


def make_branch(code="BR1", name=None):
    return Branch.objects.create(
        code=code, name=name or f"Branch {code}", city="X", address="A", phone="1", email=f"{code.lower()}@x.com",
    )


def make_user(username, role_code, branch=None, password="Passw0rd!123"):
    role = make_role(role_code)
    return User.objects.create_user(
        username=username, email=f"{username}@x.com", password=password, role=role, branch=branch,
    )


def make_course(code="CS-101", title="Test Course"):
    return Course.objects.create(code=code, title=title, duration_months=6, total_fee=50000)


def make_batch(branch, course, code="BAT-1", name="Batch 1"):
    return Batch.objects.create(
        code=code, name=name, course=course, branch=branch,
        start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
    )


def make_student(username, branch, *, reg_no=None, batch=None, course=None, role=Role.STUDENT):
    user = make_user(username, role, branch=branch)
    student = StudentProfile.objects.create(
        user=user, reg_no=reg_no or f"REG-{username}", batch=batch, course=course,
    )
    return student


def enrol(student, course, batch, status=CourseEnrolment.STATUS_ACTIVE):
    return CourseEnrolment.objects.create(student=student.user, course=course, batch=batch, status=status)


def mark_attendance(student_user, batch, *, total=10, present=10):
    """Create `total` lectures in `batch` with `present` PRESENT marks for the student."""
    course = batch.course
    subject = Subject.objects.get_or_create(course=course, code="SUB-1", defaults={"title": "Subject"})[0]
    teacher = make_user(f"teacher-{batch.pk.hex[:6]}", Role.TEACHER, branch=batch.branch)
    tt = Timetable.objects.create(
        batch=batch, subject=subject, teacher=teacher, day_of_week="MONDAY",
        start_time="09:00", end_time="10:00",
    )
    for i in range(total):
        lec = Lecture.objects.create(timetable=tt, date=date(2026, 1, 1) + timedelta(days=i), topic="t")
        status = "PRESENT" if i < present else "ABSENT"
        from academics.models import Attendance
        Attendance.objects.create(lecture=lec, student=student_user, status=status)


def base_offer(actor, branch=None, **kwargs):
    from placements.services import PlacementService

    data = {
        "company_name": "Acme Corp",
        "job_title": "Software Engineer",
        "job_type": "FULL_TIME",
        "status": "OPEN",
        "branch": branch,
        **kwargs,
    }
    return PlacementService.create_offer(actor, data)


