"""
Structured software (and Mechanical domain) selection for checkbox courses.

Backwards-compatible: courses with no configured ``software_options`` /
``domain_options`` keep the legacy behaviour - ``softwares`` is any list of
non-empty strings, no unknown-option rejection, no count enforcement.

For a checkbox-configured course (``Course.software_options`` non-empty, and/or
``Course.domain_options`` non-empty - typically ``duration_months >= 3``):

* unknown options not in the allowed pool are rejected;
* duplicate entries are removed; canonical option names are preserved;
* every ``mandatory_softwares`` / ``mandatory_domains`` entry is present;
* the number of *user-chosen optional* softwares equals
  ``selectable_software_count`` (when configured);
* the number of *user-chosen optional* domains equals
  ``selectable_domain_count`` (when configured);
* software choices and domain choices are validated independently;
* the persisted result is the combined normalized list (softwares + mandatory +
  chosen domains) stored in ``CourseEnrolment.softwares``.

Failures raise :class:`institute_crm.exceptions.ValidationFailed` with
field-level ``field_errors`` so API clients can render inline messages.
"""
from __future__ import annotations

from institute_crm.exceptions import ValidationFailed

# --------------------------------------------------------------------- shapes

def _clean_string_list(value, *, field_name):
    """Return a de-duplicated list of trimmed non-empty strings."""
    if value in (None, "", [], ()):  # noqa: PLC1901
        return []
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ValidationFailed(
            f"Send {field_name} as a list of names.",
            field_errors={field_name: ["Send a list of names, e.g. [\"AutoCAD\", \"SolidWorks\"]."]},
            code="invalid_softwares",
        )
    cleaned = []
    for item in value:
        if item is None:
            continue
        if not isinstance(item, str):
            raise ValidationFailed(
                f"Every {field_name} entry must be a string.",
                field_errors={field_name: ["Every entry must be a string."]},
                code="invalid_softwares",
            )
        text = item.strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


# ----------------------------------------------------------------- accessors

def _software_options(course) -> list[str]:
    return list(getattr(course, "software_options", None) or [])


def _mandatory_softwares(course) -> list[str]:
    return list(getattr(course, "mandatory_softwares", None) or [])


def _domain_options(course) -> list[str]:
    return list(getattr(course, "domain_options", None) or [])


def _mandatory_domains(course) -> list[str]:
    return list(getattr(course, "mandatory_domains", None) or [])


def _selectable_software_count(course):
    return getattr(course, "selectable_software_count", None)


def _selectable_domain_count(course):
    return getattr(course, "selectable_domain_count", None)


def uses_checkbox_selection(course) -> bool:
    """True when software and/or domain selection is checkbox-configured."""
    return bool(_software_options(course)) or bool(_domain_options(course))


# ----------------------------------------------------------------- validation

def normalize_and_validate_softwares(
    course,
    raw_softwares=None,
    raw_domains=None,
    *,
    field_name="softwares",
    domain_field_name="domains",
) -> list[str]:
    """Validate a software selection for ``course`` and return combined list.

    ``raw_softwares`` is the submitted ``softwares`` list; ``raw_domains`` an
    optional separate ``domains`` list. Domain entries may also be embedded in
    ``raw_softwares``. Returns the canonical combined list (deduplicated,
    canonical names, mandatory included) suitable for ``CourseEnrolment.softwares``.
    """
    software_pool = _software_options(course)
    domain_pool = _domain_options(course)
    mandatory_software = _mandatory_softwares(course)
    mandatory_domains = _mandatory_domains(course)
    checkbox_software = bool(software_pool)
    checkbox_domain = bool(domain_pool)

    submitted_softwares = _clean_string_list(raw_softwares, field_name=field_name)
    submitted_domains = _clean_string_list(raw_domains, field_name=domain_field_name)

    # Split submitted software list into software vs. domain entries. Domain
    # selections are validated independently of software selections.
    software_from_main = [s for s in submitted_softwares if s not in domain_pool]
    domain_from_main = [s for s in submitted_softwares if s in domain_pool]
    user_domains = list(dict.fromkeys(submitted_domains + domain_from_main))

    # ---- legacy path: no checkbox configuration --------------------------
    if not checkbox_software and not checkbox_domain:
        combined = list(dict.fromkeys(submitted_softwares + user_domains))
        return combined

    # ---- unknown option rejection ---------------------------------------
    allowed = set(software_pool) | set(mandatory_software) | set(domain_pool) | set(mandatory_domains)
    unknown = [s for s in software_from_main if s not in allowed]
    if checkbox_software and unknown:
        raise ValidationFailed(
            "Unknown software option(s): " + ", ".join(unknown),
            field_errors={field_name: [f"'{s}' is not an available option for this course." for s in unknown]},
            code="unknown_software_option",
        )
    unknown_domains = [d for d in user_domains if d not in domain_pool and d not in mandatory_domains]
    if checkbox_domain and unknown_domains:
        raise ValidationFailed(
            "Unknown domain option(s): " + ", ".join(unknown_domains),
            field_errors={domain_field_name: [f"'{d}' is not an available domain for this course." for d in unknown_domains]},
            code="unknown_domain_option",
        )

    # ---- user-chosen optional software (excludes mandatory + domains) ----
    mandatory_software_set = set(mandatory_software)
    domain_pool_set = set(domain_pool)
    user_chosen_software = [
        s for s in software_from_main
        if s in set(software_pool) and s not in mandatory_software_set and s not in domain_pool_set
    ]
    user_chosen_software = list(dict.fromkeys(user_chosen_software))

    selectable_software_count = _selectable_software_count(course)
    if checkbox_software and selectable_software_count is not None:
        required = int(selectable_software_count)
        chosen = len(user_chosen_software)
        if chosen < required:
            raise ValidationFailed(
                f"Select {required} software option(s); {chosen} selected. "
                f"Select {required - chosen} more.",
                field_errors={field_name: [f"Select exactly {required} software option(s); {chosen} selected."]},
                code="too_few_softwares",
            )
        if chosen > required:
            raise ValidationFailed(
                f"Select {required} software option(s); {chosen} selected. "
                f"Remove {chosen - required}.",
                field_errors={field_name: [f"Select exactly {required} software option(s); {chosen} selected."]},
                code="too_many_softwares",
            )

    # ---- mandatory software presence ------------------------------------
    # mandatory entries are auto-added below; nothing to reject since unknown
    # submissions are already filtered. (Mandatory are locked in the UI.)

    # ---- user-chosen optional domains -----------------------------------
    mandatory_domain_set = set(mandatory_domains)
    domain_pool_set = set(domain_pool)
    user_chosen_domains = [d for d in user_domains if d in domain_pool_set and d not in mandatory_domain_set]
    user_chosen_domains = list(dict.fromkeys(user_chosen_domains))

    selectable_domain_count = _selectable_domain_count(course)
    if checkbox_domain and selectable_domain_count is not None:
        required_d = int(selectable_domain_count)
        chosen_d = len(user_chosen_domains)
        if chosen_d < required_d:
            raise ValidationFailed(
                f"Select {required_d} domain(s); {chosen_d} selected. Select {required_d - chosen_d} more.",
                field_errors={domain_field_name: [f"Select exactly {required_d} domain(s); {chosen_d} selected."]},
                code="too_few_domains",
            )
        if chosen_d > required_d:
            raise ValidationFailed(
                f"Select {required_d} domain(s); {chosen_d} selected. Remove {chosen_d - required_d}.",
                field_errors={domain_field_name: [f"Select exactly {required_d} domain(s); {chosen_d} selected."]},
                code="too_many_domains",
            )

    # ---- build combined normalized output -------------------------------
    combined: list[str] = []

    def _add(value):
        if value and value not in combined:
            combined.append(value)

    if checkbox_software:
        # mandatory first (locked), then canonical pool order for optional picks
        for m in mandatory_software:
            _add(m)
        for s in software_pool:
            if s in user_chosen_software:
                _add(s)
        # keep any user software not in pool (already rejected if checkbox; safe)
        for s in user_chosen_software:
            _add(s)
    else:
        for s in submitted_softwares:
            if s in domain_pool_set:
                continue
            _add(s)

    if checkbox_domain:
        for d in mandatory_domains:
            _add(d)
        for d in domain_pool:
            if d in user_chosen_domains:
                _add(d)
    else:
        for d in user_domains:
            _add(d)

    return combined
