"""Deterministic batch-grouping rules for the student profile API.

Source of truth is the normalized ``academics.CourseEnrolment`` table (never
comma-separated batch names, never duplicated enrolment state on the profile).
``StudentProfile.batch`` is a synchronized "current batch" shortcut; it is *not*
the source of truth for these groups.

Deterministic group rules (documented; applied identically on web and mobile):

* **Dropped / soft-deleted enrolments never appear** in any group.
* **completed_batches** — live enrolments with status ``COMPLETED``.
  Completion is an explicit status, never inferred from dates.
* **pending_batches** — live enrolments with status ``PENDING`` (scheduled
  future enrolments). A future-dated enrolment created as ``PENDING`` lands
  here; nothing is inferred from a batch's start date at read time.
* **ongoing_batch** — a single currently-active enrolment (status ``ACTIVE``).
  Selection order is deterministic: the live ACTIVE enrolment whose batch is
  ``StudentProfile.batch``; else the most recently enrolled (``enrolled_at``
  desc, then id desc); else ``None``. ACTIVE enrolments not chosen as ongoing
  are still live, but the profile surfaces one current batch.
"""
from __future__ import annotations

from typing import Any

BATCH_LIVE_STATUSES = ("ACTIVE", "PENDING")


def _batch_summary(enrolment) -> dict[str, Any]:
    batch = enrolment.batch
    course = getattr(batch, "course", None)
    branch = getattr(batch, "branch", None)
    return {
        "id": str(batch.pk) if batch is not None else None,
        "name": getattr(batch, "name", None),
        "code": getattr(batch, "code", None),
        # course
        "course_id": str(getattr(batch, "course_id", "")) or None,
        "course_title": getattr(course, "title", None),
        "course_code": getattr(course, "code", None),
        # branch
        "branch_id": str(getattr(batch, "branch_id", "")) or None,
        "branch_name": getattr(branch, "name", None),
        # dates
        "start_date": batch.start_date.isoformat() if getattr(batch, "start_date", None) else None,
        "end_date": batch.end_date.isoformat() if getattr(batch, "end_date", None) else None,
        # enrolment linkage
        "enrolment_id": str(enrolment.pk),
        "enrolment_status": enrolment.status,
        "enrolled_at": enrolment.enrolled_at.isoformat() if enrolment.enrolled_at else None,
        # SOFTWARES taught for this enrolment (canonical combined list).
        "softwares": list(getattr(enrolment, "softwares", None) or []),
    }


def _live_enrolments(obj) -> list:
    try:
        enrolments = list(obj.user.enrolments.all())
    except Exception:
        return []
    out = []
    for enrolment in enrolments:
        if getattr(enrolment, "is_deleted", False):
            continue
        batch = getattr(enrolment, "batch", None)
        if batch is None or getattr(batch, "is_deleted", False):
            continue
        out.append(enrolment)
    return out


def batch_groups(obj) -> dict[str, Any]:
    """Return ``completed_batches`` / ``pending_batches`` / ``ongoing_batch``."""
    live = _live_enrolments(obj)

    completed = [e for e in live if e.status == "COMPLETED"]
    completed.sort(key=lambda e: (e.batch.end_date, str(e.pk)), reverse=True)

    pending = [e for e in live if e.status == "PENDING"]
    pending.sort(key=lambda e: (e.batch.start_date, str(e.pk)))

    active = [e for e in live if e.status == "ACTIVE"]
    ongoing = None
    if active:
        current_batch_id = getattr(obj, "batch_id", None)
        active.sort(key=lambda e: (str(e.enrolled_at or ""), str(e.pk)), reverse=True)
        chosen = next((e for e in active if e.batch_id == current_batch_id), None) or active[0]
        ongoing = _batch_summary(chosen)

    return {
        "completed_batches": [_batch_summary(e) for e in completed],
        "pending_batches": [_batch_summary(e) for e in pending],
        "ongoing_batch": ongoing,
    }
