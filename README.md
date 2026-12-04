# Coaching-Institute-CRM

## Shivajinagar fee catalog

The 58 unique courses and their Shivajinagar batches are defined in
`institute_crm/academics/data/shivajinagar_fee_catalog.json`. This data represents 60
entries from the Mechanical, Civil, and Electrical fee sheets; the identical Navisworks
and BIM 360 Design offerings are shared between the Civil and Electrical lists.

Preview the seed operation from the Django project directory:

```powershell
python manage.py seed_shivajinagar_catalog
```

Apply missing records with:

```powershell
python manage.py seed_shivajinagar_catalog --apply
```

The command is idempotent. It creates the Shivajinagar branch if needed, creates or
refreshes safe-to-update course catalog rows, and creates one batch per course. It stops
if a course is already used by another branch, an enrolment, or a directly linked student
and its fee-sheet values differ.

## Student cancellations & removal

`StudentProfile.admission_status` tracks the admission lifecycle: `PENDING`, `ACTIVE`,
`ENROLLED`, `CANCELLED`.

* **Cancel admission** - `POST /api/v1/profiles/students/{reg_no}/cancel-admission/`
  `{reason}`. **Receptionist (`RECEPTIONIST`) only.** Marks a non-enrolled admission
  cancelled (records `cancellation_reason`, `cancelled_at`; audited); a cancelled
  student cannot be enrolled until reinstated. Shown only in the receptionist
  student directory.
* **Delete student** - `DELETE /api/v1/profiles/students/{reg_no}/`
  `{confirm: true, reason}`. **Super Admin (`SUPER_ADMIN`) + Branch Admin
  (`BRANCH_ADMIN`) only.** Deletes **any** student (not just cancelled admissions)
  from active views, shown for every student in the superadmin + branch-admin student
  directory. Requires explicit confirmation; unauthorized callers rejected (`403`);
  cross-branch records hidden (`404`). Branch isolation preserved. (Legacy:
  receptionist may still remove an eligible cancelled-admission record at the API
  level; the receptionist UI uses cancel admission.)
* `GET .../deletion-eligibility/` reports cancelled-admission removal eligibility.

Removal is a **soft delete** (`is_deleted`, `deleted_at`, `deletion_reason`,
`deleted_by`) - history, related records (enrolment, fee plan, audit) are retained;
nothing is hard-erased; the student + account are hidden and cannot sign in.

## Branch filters

Super Admin can filter students and staff by branch:

* `GET /api/v1/profiles/students/?branch_id=<id>` or repeated/comma `branch_ids=`
* `GET /api/v1/profiles/teachers/?branch_id=...&branch_ids=...`
* `GET /api/v1/accounts/users/?branch_id=...&branch_ids=...`

Filters only **narrow**. Branch-level scoping is applied unconditionally first; a
non-global caller cannot read another branch's records by changing a URL, request, or
filter value. Other roles remain limited to their authorized branch. The student
directory adds a "Clear filters" reset; summary counts and pagination respect the filter.

## Teacher assignments

`academics.TeacherAssignment` binds a **teacher + branch + course** (one row per triple;
partial-unique; soft-deleted; audited). Branch Admins manage assignments in their own
branch; Super Admins have system-wide access. Existing batch-level assignment
(`Batch.teachers`) and per-slot `Timetable.teacher` are preserved; teacher visibility is
the union; teachers with no course assignment still work.

Endpoints under `/api/v1/academics/teacher-assignments/`:

* `GET` list (scoped; `teacher_id`/`branch_id`/`course_id` narrow; `my` own)
* `POST` `{teacher, branch, course | course_ids[], notes}` — assign teacher to branch +
  course(s). Validates active TEACHER role; teacher not in another branch (an unassigned
  teacher is moved into the branch); **selected courses must belong to that branch**
  (offered by an active batch); rejects invalid and duplicate assignments (`400`/`409`);
  cross-branch denied (`403`).
* `PATCH` change teacher/branch/course/notes with full re-validation + duplicate check.
* `DELETE` soft-delete (course lists stay accurate).
* `GET available-courses/?branch_id=` — courses offered at a branch (branch-scoped).

## Student profile editing

Authorized staff (`RECEPTIONIST`, `ADMISSION_COUNSELOR`, `BRANCH_ADMIN`,
`SUPER_ADMIN`) can `PATCH /api/v1/profiles/students/{reg_no}/`. **Every supported
profile field is editable**: personal (`dob`, `gender`, `blood_group`, `address`,
`emergency_contact`, `secondary_phone`), guardian (`guardian_name`,
`guardian_phone`, `guardian_relationship`), academic (`course`, `academic_branch`,
`source_course_label`, `source_softwares`, `documents_url`), and fee terms
(`agreed_fee`, `fee_notes`). Contact (`first_name`, `last_name`, `email`, `phone`) is updated
through `/api/v1/accounts/users/{id}/`. **Fee terms:** only `agreed_fee` (agreed/billed fee) and `fee_notes` are
editable; **`discount_amount`, `concession_amount`, `scholarship_amount` are
removed** and there is no `net_fee`. **System-managed fields are protected**:
`reg_no`, `id`, `user`, `created_at`, `updated_at`, `deleted_at`, `version`,
`is_deleted`, `deleted_by`, `admission_status`, `cancellation_*`, `deletion_*`,
and computed read-only values cannot be set. Validation + existing permission
rules are re-applied; non-authorized callers are rejected (`403`); saved changes
are reflected everywhere. The "Edit Student Profile" dialog exposes all fields
with loading / success / error feedback.

## Assign batch to unassigned student

`POST /api/v1/profiles/students/{reg_no}/assign-batch/` `{batch}` (or clear with
`null`). Staff-only. Validates **batch is active and in the student's branch**,
**batch course matches the student's course** when set, student is active and
not cancelled, no conflicting live enrolment, and batch capacity. Works for
both **assigning an unassigned student** and **changing an already-assigned
student's batch**. Syncs `StudentProfile.batch`, audited. The student dialog
offers a batch picker (valid batches only; empty/loading/success/error states).
Missing/incomplete course & batch assignments are handled safely.

**Batch history is preserved.** A reassignment does NOT overwrite the prior
batch record: the existing live `CourseEnrolment` is closed (status `DROPPED`,
row retained) and a NEW enrolment is opened in the target batch, atomically.
`CourseEnrolment` statuses are `ACTIVE` (ongoing), `PENDING` (scheduled
future), `COMPLETED`, `DROPPED`. The old `unique_together(student, course)`
is replaced by a partial unique constraint allowing at most ONE *live*
(`is_deleted=false`, status `ACTIVE`/`PENDING`) enrolment per student + course
while retaining full history. Dropped/soft-deleted enrolments never appear in
the groupings below.

Every profile exposes three deterministic batch groupings (source of truth =
`CourseEnrolment`, not comma-separated text):

* `completed_batches` — live enrolments with status `COMPLETED`.
* `pending_batches` — live enrolments with status `PENDING` (scheduled future).
* `ongoing_batch` — single live `ACTIVE` enrolment; prefers
  `StudentProfile.batch`, else latest `enrolled_at`; `null` when none.

Each entry includes `id`, `name`, `code`, `course_id`, `course_title`,
`course_code`, `branch_id`, `branch_name`, `start_date`, `end_date`,
`enrolment_id`, `enrolment_status`, `enrolled_at`. Completion is explicit, not
inferred from dates.

## Finance: fee summary, installment plans, payments, receipts

**Derived, never cached on `StudentProfile`.** `agreed_fee` is the student's
agreed/billed fee; everything else is computed live from `finance` records
(`FinanceService.student_fee_summary`, also at
`GET /api/v1/finance/installments/student-summary/?student_id=` and on the
student profile `fee_summary`):

* **Fees Paid** (`total_paid` / `fees_paid`) = Σ non-deleted `Payment.amount`
  − Σ approved `Refund.amount`. A receipt is evidence of a payment and never
  adds money twice.
* **Pending Balance** (`pending_balance`) = max(billed − fees paid, 0).
  `billed` = scheduled installment total when a schedule exists, else
  `agreed_fee`. Zero floor. **`outstanding_balance` is a deprecated alias of
  `pending_balance`.** `net_fee`, `discount_amount`, `concession_amount`,
  `scholarship_amount` are removed.
* **Next Due** (`next_due_date` / `next_due`) = earliest installment with an
  unpaid remainder when pending > 0, else `null`.
* **Fee status** (`fee_status`): `PAID` / `PENDING` / `PARTIALLY_PAID` / `OVERDUE`.
* Recomputed after every payment, payment edit, refund, and schedule change.

**Per-student installment plans** (`finance.StudentFeePlan`). Not every student
goes through one global course `FeeStructure`; `Installment.fee_structure` is
nullable and `Installment.fee_plan` links a per-student plan. Installment
statuses: `PENDING` / `PARTIALLY_PAID` / `PAID` / `OVERDUE` (a partial payment
reduces the remainder; `PAID` only when covered; overdue when unpaid + past
due; `overdue` flag also exposed). `/finance/installments/`,
`/finance/payments/`, `/finance/receipts/`, `/finance/fee-plans/`, `/finance/refunds/`
are coherent for web + mobile.

**Admission installment plan** (`POST /api/v1/accounts/users/create-student/`):
reception supplies `num_installments` + `installments[]` (`due_date`, `amount`
each; 1 = single payment; any custom count; a deposit is a scheduled row).
Server validates count ≥ 1, count match, non-negative amounts, valid ordered
dates, and **scheduled amounts reconcile exactly to `agreed_fee`**; admission +
schedule are created **atomically**. Also `POST /api/v1/finance/fee-plans/create-plan/`.

**Payments** (`POST /api/v1/finance/payments/record-payment/`): record partial
or full payment (optional `installment_id`); creates a linked `Receipt`
(reflects amount; not double counted). **Edit a recorded payment amount**:
`POST|PATCH /api/v1/finance/payments/{id}/edit-amount/` `{amount}` or
`PATCH /api/v1/finance/payments/{id}/` `{amount}`; records `amount_updated_by`
+ `amount_updated_at`, audit trail, keeps receipt linked, reconciles.
Transaction + `select_for_update` locking; concurrent edits can't corrupt
balances. Receipts are read-only (`/finance/receipts/`); a receipt row alone
never mutates balances.

**Permissions.** Finance writes require **`RECEPTIONIST`, `BRANCH_ADMIN`,
`SUPER_ADMIN`, `ACCOUNTANT`**; existing **branch isolation** applied;
unauthorized roles / cross-branch requests rejected. All sensitive changes
written to `AuditLog`. (Previously authenticated-only.)

**Legacy migration.** `users_profiles` migration `0010` drops
`discount_amount`/`concession_amount`/`scholarship_amount`; `finance` migration
`0003_preserve_legacy_fee_adjustments` runs first, snapshotting each student's
legacy adjustments + effective billed fee + pending balance into finance-owned
`LegacyFeeAdjustment`, re-pointing `agreed_fee` to effective billed when no
schedule overrides, preserving payments/refunds/installments — amount owed is
unchanged. No computed total is stored on `StudentProfile`.

## User Access & Roles filters (Super Admin)

`GET /api/v1/accounts/users/` accepts combined `name`, `email`, `reg_no`,
`course_id`, `batch_id`, `branch_id` (+ `role`, `search`, `is_active`). Filters
are applied server-side **after** the actor's visibility scope; results,
pagination (`page`/`page_size`) and counts reflect active filters; non-global
callers can't widen scope. User Management page exposes all filters + Clear
filters + pagination.

### Teacher dashboard

`GET /api/v1/academics/teacher-dashboard/` (teachers only; own scope) returns assigned
courses + branch, batches, **students enrolled per assigned course**, weekly/today
**schedule**, **attendance/progress**, **notices** (announcements), notifications,
**upcoming activities**, and **tasks** (submissions to grade) — all restricted to the
teacher's own assignments and branch.


## Student admission welcome email (Gmail SMTP)

When a new student is admitted via `POST /api/v1/accounts/users/create-student/`,
exactly one **welcome email** is sent **after** the admission transaction commits,
outside the DB transaction. A **strong, server-generated temporary password** is
used; it is held in process memory only long enough to render + deliver, is never
persisted in plaintext, logged, returned in the API response, or placed in
browser state, and cannot be retried. The create-student response drops
`temporary_password` and adds a truthful, secret-free `welcome_email` status
(`sent`, `failed`, `disabled`, `not_configured`, `test_mode_blocked`, `scheduled`,
`needs_follow_up`). **Email errors never roll back a committed admission** and
never imply failure; staff follow up via the existing account-recovery process
(Forgot password), no raw password is kept to enable retries. The admission UI
shows whether the email was sent or needs follow-up; it never shows a password.

**First login.** Newly admitted students get `must_change_password=true`. They
can still authenticate, but are required to replace the temporary password via
the existing `POST /api/v1/accounts/auth/change-password/` flow before using any
other endpoint (`403 password_change_required` otherwise); only `auth/me`,
`auth/change-password`, `auth/forgot-password`, `auth/reset-password`, and
`auth/logout` remain reachable. The web app forces this step on first sign-in.
Recovery (`auth/reset-password`) also clears the flag. No plaintext is stored.

### Email content & provider
One responsive, accessible HTML email + plain-text alternative, exact Graphix
copy, escaped values, no fee balances/documents/attachments/tracking pixels.
Subject: `Welcome to the Graphix Family! | Student Portal Login Details`.
Placeholders `[Student Name]`, `[Registration ID]`, `[Username]`, `[Password]`,
`[Student Portal Link]` map to name, `StudentProfile.reg_no`, `User.username`,
the temporary password, and `STUDENT_PORTAL_LOGIN_URL`. Sending happens only
backend-side; the browser never receives Gmail credentials and never calls
Gmail. Provider is a small adapter (`accounts/services/email_provider.py`);
`console` (sanitized local log, no network) for dev/tests, `smtp` sends through
Django's SMTP email backend, configured for Gmail. Nothing sends by default.

### Email backend (Django SMTP via Gmail)
`institute_crm/settings.py` configures Django's
`django.core.mail.backends.smtp.EmailBackend` for Gmail SMTP:

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend   # default
EMAIL_HOST=smtp.gmail.com                                   # default
EMAIL_PORT=587                                              # default
EMAIL_USE_TLS=true                                          # default (STARTTLS)
```

### Environment (backend only; `.env` is git-ignored; never commit secrets)
Set in `institute_crm/.env` or deployment secrets. Full list in
`institute_crm/.env.example`.

```
GMAIL_USERNAME=                        # Gmail account username/address for SMTP auth
GMAIL_APP_PASSWORD=                    # 16-char Gmail APP PASSWORD (not the account password);
                                       #   https://myaccount.google.com/apppasswords (needs 2FA);
                                       #   backend-only; never commit/log/echo
GMAIL_FROM_EMAIL=                      # optional; defaults to GMAIL_USERNAME (or use a configured alias)
EMAIL_FROM_NAME=                       # optional sender display name; defaults to institute name
```

Django-named aliases are also accepted: `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`DEFAULT_FROM_EMAIL`. If neither sender variable is set, the Gmail username is
used as the sender. No credentials are hardcoded; **no mail is attempted
without a configured Gmail username and app password.**

### Welcome-email delivery settings
```
EMAIL_PROVIDER=console                 # console (default) | smtp
WELCOME_EMAIL_ENABLED=false            # MUST be true to send
WELCOME_EMAIL_TEST_MODE=true           # test mode (default) is FAIL CLOSED
WELCOME_EMAIL_TEST_RECIPIENTS=         # comma-separated allowlist; empty => refuse
STUDENT_PORTAL_LOGIN_URL=              # e.g. http://localhost:5173
INSTITUTE_NAME=Infinite Graphix Technologies Private Limited
```

### Enable Gmail sending
1. Create a Gmail account; enable **2-Step Verification**; generate a
   **Gmail app password** at `https://myaccount.google.com/apppasswords`.
   Never use or commit the normal account password. Never paste credentials
   into chat, examples, tests, frontend, or logs; a leaked app password should
   be **revoked + regenerated** in Google Account settings.
2. Put values ONLY in ignored `institute_crm/.env` or deployment secrets:
   `GMAIL_USERNAME=your-gmail@gmail.com`,
   `GMAIL_APP_PASSWORD=<16-char app password>`. The Gmail username is used as
   the sender by default; set `GMAIL_FROM_EMAIL=your-gmail@gmail.com` only to
   override it with the account address or a configured alias.
3. Set `STUDENT_PORTAL_LOGIN_URL` to your frontend sign-in URL.
4. **Test mode (recommended):** `EMAIL_PROVIDER=smtp`,
   `WELCOME_EMAIL_ENABLED=true`, `WELCOME_EMAIL_TEST_MODE=true`,
   `WELCOME_EMAIL_TEST_RECIPIENTS=your-test-inbox@example.com`. Mail goes ONLY
   to the allowlist, never the student's real address; one student's credentials
   per message; never a shared-inbox digest. Fails closed if the list is empty.
   Do NOT use a shared inbox for real student credentials.
5. **Disable:** `WELCOME_EMAIL_ENABLED=false` (nothing sends) or
   `EMAIL_PROVIDER=console`. Admission always succeeds regardless of email.

**Security:** Gmail username, app password, and sender read only from backend
env/secrets; sanitized diagnostics (no request bodies, app passwords, keys,
passwords, or credential-bearing content in logs); network delivery outside the
DB transaction and cannot roll back admission; authorization, branch isolation,
enrolment, fee-plan, sign-in, and recovery are unchanged. No DB model or queue
added.
