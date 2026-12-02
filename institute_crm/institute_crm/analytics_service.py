"""
Dashboard aggregation.

Rewritten from scratch. The previous version had two problems that mattered more than any
inefficiency:

1. It computed a ``branch_filter`` and then **never applied it**, so a branch admin's
   dashboard showed institute-wide student counts, revenue and attendance. Every figure
   crossed the tenant boundary.
2. Roughly half the response was hard-coded demo data - a fixed monthly growth series, a
   fixed branch league table, a fixed course popularity list - and the real aggregates were
   wrapped in ``or <plausible number>`` fallbacks. So an empty database reported
   "452,000 collected" and a real day with no attendance reported 92.5%. A dashboard that
   invents numbers is worse than one that shows zero, because nobody can tell which they are
   looking at.

Everything below is derived from the database and scoped through
:mod:`institute_crm.scoping`. Zero means zero.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from django.db.models import Avg, Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from academics.models import Attendance, Course, CourseEnrolment, Lecture
from academics.services import BatchService
from accounts.models import Branch, Role, User
from assignments_exams.models import Exam, Result
from crm_leads.models import Admission, Lead
from finance.models import Installment, Payment
from institute_crm.scoping import is_global, scope_to_branch
from institute_crm.utils import active

ZERO = Decimal("0.00")

#: Roles that may see money. A teacher's dashboard has no revenue panel.
FINANCE_VIEWERS = (Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.RECEPTIONIST)

#: Roles that see institute- or branch-wide operational counts rather than their own slice.
OPERATIONS_VIEWERS = (
    Role.SUPER_ADMIN,
    Role.BRANCH_ADMIN,
    Role.RECEPTIONIST,
    Role.ADMISSION_COUNSELOR,
)

#: Roles that may read placement analytics (branch-scoped).
PLACEMENT_VIEWERS = (Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.HR)

_MONEY = DecimalField(max_digits=14, decimal_places=2)


def _money_sum(queryset, field: str = "amount") -> Decimal:
    """``Sum`` that returns ``Decimal("0.00")`` rather than ``None`` for an empty set."""
    return queryset.aggregate(
        total=Coalesce(Sum(field), Value(ZERO, output_field=_MONEY), output_field=_MONEY)
    )["total"]


def _month_starts(count: int, *, ending: date) -> list[date]:
    """The first day of each of the last ``count`` months, oldest first."""
    year, month = ending.year, ending.month
    months: list[date] = []
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(months))


def _has_role(actor, allowed) -> bool:
    return is_global(actor) or getattr(actor, "role_code", None) in allowed


def _narrow_branch(queryset, branch_path: str, branch_id):
    """Narrow an already-scoped queryset to one branch.

    Applied *after* :func:`scope_to_branch`, so it can only shrink the result -
    a caller can never widen its scope by passing ``branch_id``. An unknown
    branch id simply matches nothing (fails closed).
    """
    if not branch_id:
        return queryset
    return queryset.filter(**{f"{branch_path}_id": branch_id})


class DashboardAnalyticsService:
    """Read-only cross-app aggregation for the dashboard.

    Reuses each app's scoping rather than re-deriving it: the batch anchor comes from
    :meth:`academics.services.BatchService.visible_batches`, so a teacher's dashboard
    automatically covers the batches they teach and nothing else.
    """

    @staticmethod
    def dashboard(actor: User, *, months: int = 6, branch_id=None) -> dict:
        today = timezone.localdate()
        months = max(1, min(int(months or 6), 24))
        branch_id = str(branch_id).strip() if branch_id else None

        batches = BatchService.visible_batches(actor)
        if branch_id:
            # Narrow-only: visible_batches has already applied the caller's scope.
            batches = batches.filter(branch_id=branch_id)
        batch_ids = list(batches.values_list("id", flat=True))

        payload = {
            "generated_at": timezone.now(),
            "scope": DashboardAnalyticsService._scope(
                actor, batch_count=len(batch_ids), branch_id=branch_id
            ),
            "cards": DashboardAnalyticsService._cards(
                actor, batch_ids=batch_ids, today=today, branch_id=branch_id
            ),
            "charts": DashboardAnalyticsService._charts(
                actor, batch_ids=batch_ids, today=today, months=months, branch_id=branch_id
            ),
        }
        return payload

    # ------------------------------------------------------------------- parts

    @staticmethod
    def _scope(actor: User, *, batch_count: int, branch_id=None) -> dict:
        actor_branch = getattr(actor, "branch", None)
        if branch_id:
            # The caller explicitly narrowed to one branch; report that scope honestly.
            branch_name = (
                active(Branch).filter(pk=branch_id).values_list("name", flat=True).first()
            )
            resolved_id = str(branch_id)
            all_branches = False
        else:
            branch_name = actor_branch.name if actor_branch else None
            resolved_id = str(actor_branch.pk) if actor_branch else None
            all_branches = is_global(actor)
        return {
            "role": getattr(actor, "role_code", None),
            "branch_id": resolved_id,
            "branch_name": branch_name,
            "all_branches": all_branches,
            "visible_batches": batch_count,
            "shows_finance": _has_role(actor, FINANCE_VIEWERS),
        }

    @staticmethod
    def _cards(actor: User, *, batch_ids: list, today: date, branch_id=None) -> dict:
        cards = {
            "total_students": _narrow_branch(
                scope_to_branch(
                    active(User).filter(role__code=Role.STUDENT, is_active=True), actor
                ),
                "branch",
                branch_id,
            ).count(),
            "total_teachers": _narrow_branch(
                scope_to_branch(
                    active(User).filter(role__code=Role.TEACHER, is_active=True), actor
                ),
                "branch",
                branch_id,
            ).count(),
            "active_batches": BatchService.filter_batches(
                actor, branch_id=branch_id, status="running"
            ).count(),
            "active_courses": (
                active(Course).count()
                if is_global(actor) and not branch_id
                else active(Course).filter(batches__id__in=batch_ids).distinct().count()
            ),
            "upcoming_exams": active(Exam)
            .filter(batch_id__in=batch_ids, exam_date__gte=timezone.now())
            .count(),
        }
        cards.update(DashboardAnalyticsService._attendance_card(batch_ids=batch_ids, today=today))

        if _has_role(actor, OPERATIONS_VIEWERS):
            leads = _narrow_branch(scope_to_branch(active(Lead), actor), "branch", branch_id)
            cards["open_leads"] = leads.exclude(
                stage__in=[Lead.STAGE_ADMITTED, Lead.STAGE_LOST]
            ).count()
            cards["admissions_this_month"] = (
                _narrow_branch(
                    scope_to_branch(active(Admission), actor, branch_path="batch__branch"),
                    "batch__branch",
                    branch_id,
                )
                .filter(admission_date__gte=today.replace(day=1))
                .count()
            )

        if _has_role(actor, FINANCE_VIEWERS):
            payments = _narrow_branch(
                scope_to_branch(active(Payment), actor, branch_path="student__branch"),
                "student__branch",
                branch_id,
            )
            installments = _narrow_branch(
                scope_to_branch(active(Installment), actor, branch_path="student__branch"),
                "student__branch",
                branch_id,
            )
            collected_total = _money_sum(payments)
            collected_month = _money_sum(
                payments.filter(payment_date__date__gte=today.replace(day=1))
            )
            outstanding = _money_sum(
                installments.filter(status__in=["PENDING", "OVERDUE"])
            )
            # Anything unpaid whose due date has passed, whether or not a nightly job has
            # got round to re-flagging it as OVERDUE.
            overdue = _money_sum(
                installments.filter(
                    status__in=["PENDING", "OVERDUE"], due_date__lt=today
                )
            )
            cards.update(
                {
                    "total_fee_collection": collected_total,
                    "collection_this_month": collected_month,
                    "pending_fees": outstanding,
                    "overdue_fees": overdue,
                }
            )

        return cards

    @staticmethod
    def _attendance_card(*, batch_ids: list, today: date) -> dict:
        """Today's attendance percentage, or ``None`` when nothing has been marked yet.

        ``None`` is the honest answer for "no sessions marked today" and the UI renders it as
        a dash. The previous code returned 92.5 here.
        """
        marks = active(Attendance).filter(
            lecture__date=today, lecture__timetable__batch_id__in=batch_ids
        )
        totals = marks.aggregate(
            total=Count("id"),
            attended=Count("id", filter=Q(status__in=["PRESENT", "LATE"])),
            excused=Count("id", filter=Q(status="EXCUSED")),
        )
        countable = (totals["total"] or 0) - (totals["excused"] or 0)
        percentage = (
            round((totals["attended"] or 0) / countable * 100, 1) if countable else None
        )
        return {
            "todays_attendance_pct": percentage,
            "todays_sessions": active(Lecture)
            .filter(date=today, timetable__batch_id__in=batch_ids)
            .count(),
            "todays_marks_recorded": totals["total"] or 0,
        }

    @staticmethod
    def _charts(
        actor: User, *, batch_ids: list, today: date, months: int, branch_id=None
    ) -> dict:
        charts = {
            "course_popularity": DashboardAnalyticsService._course_popularity(batch_ids),
            "attendance_trend": DashboardAnalyticsService._attendance_trend(
                batch_ids=batch_ids, today=today, months=months
            ),
        }

        if _has_role(actor, OPERATIONS_VIEWERS):
            charts["lead_funnel"] = DashboardAnalyticsService._lead_funnel(
                actor, branch_id=branch_id
            )
            charts["growth_and_revenue"] = DashboardAnalyticsService._growth_and_revenue(
                actor, today=today, months=months, branch_id=branch_id
            )

        if is_global(actor):
            charts["branch_performance"] = DashboardAnalyticsService._branch_performance(
                branch_id=branch_id
            )

        if _has_role(actor, (Role.SUPER_ADMIN, Role.BRANCH_ADMIN, Role.TEACHER)):
            charts["exam_performance"] = DashboardAnalyticsService._exam_performance(batch_ids)

        charts["recent_activity"] = DashboardAnalyticsService._recent_activity(
            actor, branch_id=branch_id
        )

        return charts

    # ------------------------------------------------------------ activity

    @staticmethod
    def _recent_activity(actor: User, *, branch_id=None, limit: int = 10) -> list[dict]:
        """Branch-scoped recent-activity list: the latest admissions.

        Same scoping as every other section - scope to the caller first, then narrow
        to the selected branch; nothing from another branch can appear.
        """
        admissions = (
            _narrow_branch(
                scope_to_branch(active(Admission), actor, branch_path="batch__branch"),
                "batch__branch",
                branch_id,
            )
            .select_related("student_user", "course", "batch", "batch__branch")
            .order_by("-admission_date", "-created_at")[:limit]
        )
        return [
            {
                "id": str(admission.pk),
                "type": "admission",
                "title": admission.student_user.get_full_name() or admission.student_user.username,
                "detail": admission.course.title if admission.course_id else "",
                "branch": admission.batch.branch.name if admission.batch_id else "",
                "batch": admission.batch.name if admission.batch_id else "",
                "admission_number": admission.admission_number,
                "date": admission.admission_date,
            }
            for admission in admissions
        ]

    # ------------------------------------------------------------------ series

    @staticmethod
    def _lead_funnel(actor: User, *, branch_id=None) -> list[dict]:
        """Every stage in pipeline order, including the empty ones.

        Stages with no leads have to appear or the funnel chart silently changes shape from
        one day to the next.
        """
        counts = dict(
            _narrow_branch(scope_to_branch(active(Lead), actor), "branch", branch_id)
            .values_list("stage")
            .annotate(count=Count("id"))
        )
        return [
            {"stage": label, "count": counts.get(code, 0)}
            for code, label in Lead.STAGE_CHOICES
        ]

    @staticmethod
    def _growth_and_revenue(
        actor: User, *, today: date, months: int, branch_id=None
    ) -> list[dict]:
        """Admissions and collections per month, in two grouped queries."""
        window = _month_starts(months, ending=today)
        start = window[0]

        admissions = dict(
            _narrow_branch(
                scope_to_branch(active(Admission), actor, branch_path="batch__branch"),
                "batch__branch",
                branch_id,
            )
            .filter(admission_date__gte=start)
            .annotate(bucket=TruncMonth("admission_date"))
            .values_list("bucket")
            .annotate(count=Count("id"))
        )

        shows_money = _has_role(actor, FINANCE_VIEWERS)
        revenue: dict[date, Decimal] = {}
        if shows_money:
            buckets = (
                _narrow_branch(
                    scope_to_branch(active(Payment), actor, branch_path="student__branch"),
                    "student__branch",
                    branch_id,
                )
                .filter(payment_date__date__gte=start)
                .annotate(bucket=TruncMonth("payment_date"))
                .values_list("bucket")
                .annotate(total=Sum("amount"))
            )
            # ``payment_date`` is a DateTimeField, so TruncMonth hands back a datetime while
            # the admissions series (a DateField) hands back a date. Normalise on the way in
            # rather than comparing mixed types at lookup time.
            for bucket, total in buckets:
                key = bucket.date() if isinstance(bucket, datetime) else bucket
                revenue[key] = revenue.get(key, ZERO) + (total or ZERO)

        series = []
        for month_start in window:
            row = {
                "month": month_start.strftime("%b %Y"),
                "month_start": month_start,
                "admissions": admissions.get(month_start, 0),
            }
            if shows_money:
                row["revenue"] = revenue.get(month_start, ZERO)
            series.append(row)
        return series

    @staticmethod
    def _course_popularity(batch_ids: list) -> list[dict]:
        rows = (
            active(CourseEnrolment)
            .filter(batch_id__in=batch_ids, status="ACTIVE")
            .values("course__title")
            .annotate(enrolments=Count("id"))
            .order_by("-enrolments")[:10]
        )
        return [
            {"course": row["course__title"], "enrolments": row["enrolments"]} for row in rows
        ]

    @staticmethod
    def _attendance_trend(*, batch_ids: list, today: date, months: int) -> list[dict]:
        window = _month_starts(months, ending=today)
        rows = (
            active(Attendance)
            .filter(
                lecture__timetable__batch_id__in=batch_ids,
                lecture__date__gte=window[0],
            )
            .annotate(bucket=TruncMonth("lecture__date"))
            .values("bucket")
            .annotate(
                total=Count("id"),
                attended=Count("id", filter=Q(status__in=["PRESENT", "LATE"])),
                excused=Count("id", filter=Q(status="EXCUSED")),
            )
        )
        by_month = {row["bucket"]: row for row in rows}

        series = []
        for month_start in window:
            row = by_month.get(month_start)
            countable = (row["total"] - row["excused"]) if row else 0
            series.append(
                {
                    "month": month_start.strftime("%b %Y"),
                    "month_start": month_start,
                    "percentage": round(row["attended"] / countable * 100, 1)
                    if countable
                    else None,
                    "sessions_marked": row["total"] if row else 0,
                }
            )
        return series

    @staticmethod
    def _branch_performance(*, branch_id=None) -> list[dict]:
        """Super-admin only: the branch league table, built from real rows.

        Three separate aggregates rather than one join-heavy query, because joining students,
        payments and enrolments in a single statement multiplies the rows and inflates every
        sum. When ``branch_id`` names one branch, the table narrows to that single row -
        never another branch's numbers.
        """
        branches = active(Branch).order_by("name")
        if branch_id:
            branches = branches.filter(pk=branch_id)
        branch_ids = list(branches.values_list("pk", flat=True))

        students_qs = active(User).filter(
            role__code=Role.STUDENT, is_active=True, branch__isnull=False
        )
        revenue_qs = active(Payment).filter(student__branch__isnull=False)
        enrolments_qs = active(CourseEnrolment).filter(status="ACTIVE")
        if branch_id:
            students_qs = students_qs.filter(branch_id__in=branch_ids)
            revenue_qs = revenue_qs.filter(student__branch_id__in=branch_ids)
            enrolments_qs = enrolments_qs.filter(batch__branch_id__in=branch_ids)

        students = dict(students_qs.values_list("branch_id").annotate(count=Count("id")))
        revenue = dict(
            revenue_qs.values_list("student__branch_id").annotate(total=Sum("amount"))
        )
        enrolments = dict(
            enrolments_qs.values_list("batch__branch_id").annotate(count=Count("id"))
        )

        table = [
            {
                "branch_id": str(branch.pk),
                "branch": branch.name,
                "students": students.get(branch.pk, 0),
                "active_enrolments": enrolments.get(branch.pk, 0),
                "revenue": revenue.get(branch.pk, ZERO),
            }
            for branch in branches
        ]
        table.sort(key=lambda row: row["revenue"], reverse=True)
        return table

    # --------------------------------------------------------- placements

    @staticmethod
    def placement_metrics(actor: User, *, branch_id=None) -> dict:
        """Branch-scoped placement metrics.

        Open offers, total applications, interviews scheduled, placed students
        and placement rate. Non-global callers are confined to their own branch;
        ``branch_id`` can only narrow. Requires `HR`, `BRANCH_ADMIN` or
        `SUPER_ADMIN`.
        """
        from placements.models import JobOffer, PlacementApplication, PlacementProfile

        role_code = getattr(actor, "role_code", None)
        if not (is_global(actor) or role_code in PLACEMENT_VIEWERS):
            from institute_crm.exceptions import PermissionDeniedError

            raise PermissionDeniedError(
                "Only HR, Branch Admins and Super Admins can view placement analytics.",
                code="role_not_permitted",
            )

        # Effective branch narrowing: global callers may pick; others are pinned.
        effective_branch = None
        if is_global(actor):
            effective_branch = str(branch_id).strip() if branch_id else None
        else:
            effective_branch = getattr(actor, "branch_id", None)
            if effective_branch is not None:
                effective_branch = str(effective_branch)
            # A non-global caller cannot narrow to another branch.
            if branch_id and effective_branch and str(branch_id) != effective_branch:
                effective_branch = effective_branch

        offers = active(JobOffer)
        if effective_branch:
            offers = offers.filter(Q(branch_id=effective_branch) | Q(branch__isnull=True))
        elif not is_global(actor):
            offers = offers.filter(branch__isnull=True)

        open_offers = offers.filter(status=JobOffer.STATUS_OPEN).count()
        upcoming_drives = offers.filter(
            status=JobOffer.STATUS_OPEN, drive_date__gte=timezone.now()
        ).count()

        # Applications are scoped by student branch.
        from users_profiles.models import StudentProfile

        student_scope = active(StudentProfile)
        if effective_branch:
            student_scope = student_scope.filter(
                Q(user__branch_id=effective_branch) | Q(batch__branch_id=effective_branch, batch__is_deleted=False)
            ).distinct()
        total_students = student_scope.count()

        applications = active(PlacementApplication)
        # Count applications whose offer is in scope AND whose student is in scope.
        app_filter = Q(job_offer__in=offers)
        if effective_branch:
            app_filter &= Q(student__in=student_scope)
        applications = applications.filter(app_filter).distinct()

        total_applications = applications.count()
        interviews_scheduled = applications.filter(status=PlacementApplication.INTERVIEW_SCHEDULED).count()
        selected = applications.filter(
            status__in=(PlacementApplication.SELECTED, PlacementApplication.OFFER_ACCEPTED)
        ).count()

        placement_profiles = active(PlacementProfile).filter(student__in=student_scope)
        placed_students = placement_profiles.filter(
            placement_status=PlacementProfile.PLACED
        ).count()
        # Also count distinct students selected through applications (union semantic
        # via max; a placed student with no profile flag still counts).
        placed_via_apps = applications.filter(
            status__in=(PlacementApplication.SELECTED, PlacementApplication.OFFER_ACCEPTED)
        ).values("student_id").distinct().count()
        placed_students = max(placed_students, placed_via_apps)

        placement_rate = round(placed_students / total_students * 100, 1) if total_students else 0.0

        return {
            "open_offers": open_offers,
            "upcoming_drives": upcoming_drives,
            "total_applications": total_applications,
            "active_applicants": applications.exclude(
                status__in=(PlacementApplication.WITHDRAWN, PlacementApplication.INTERESTED)
            ).count(),
            "interviews_scheduled": interviews_scheduled,
            "selected": selected,
            "placed_students": placed_students,
            "total_students": total_students,
            "placement_rate": placement_rate,
            "branch_id": effective_branch,
            "all_branches": is_global(actor) and not effective_branch,
        }

    @staticmethod
    def _exam_performance(batch_ids: list) -> list[dict]:
        """Average score and pass rate per recent exam."""
        rows = (
            active(Result)
            .filter(exam__batch_id__in=batch_ids)
            .values("exam_id", "exam__title", "exam__total_marks", "exam__exam_date")
            .annotate(
                candidates=Count("id"),
                average=Avg("marks_obtained"),
                passed=Count("id", filter=Q(marks_obtained__gte=F("exam__passing_marks"))),
            )
            .order_by("-exam__exam_date")[:12]
        )
        return [
            {
                "exam_id": str(row["exam_id"]),
                "exam": row["exam__title"],
                "total_marks": row["exam__total_marks"],
                "exam_date": row["exam__exam_date"],
                "candidates": row["candidates"],
                "average_marks": round(float(row["average"]), 2) if row["average"] else 0.0,
                "pass_rate": round(row["passed"] / row["candidates"] * 100, 1)
                if row["candidates"]
                else None,
            }
            for row in rows
        ]
