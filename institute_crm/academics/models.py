from django.db import models
from institute_crm.utils import BaseModel
from accounts.models import User, Branch

class Course(BaseModel):
    FIELD_CHOICES = [
        ('Mechanical CAD/CAM/CAE', 'Mechanical CAD/CAM/CAE'),
        ('Civil CAD', 'Civil CAD'),
        ('Electrical CAD', 'Electrical CAD'),
        ('Design & BIM', 'Design & BIM'),
        ('Data Science & AI/ML', 'Data Science & AI/ML'),
        ('IT & Software Development', 'IT & Software Development'),
        ('Cloud Computing', 'Cloud Computing'),
    ]
    code = models.CharField(max_length=50, unique=True, db_index=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, null=True)
    duration_months = models.PositiveIntegerField(default=6)
    total_fee = models.DecimalField(max_digits=10, decimal_places=2)
    field_of_engineering = models.CharField(max_length=50, choices=FIELD_CHOICES, blank=True, null=True)

    # ------------------------------------------------------------------
    # Structured software (and, for Mechanical PGD courses, domain) selection.
    #
    # Backwards-compatible: every field has a safe default, and any course with
    # no configured ``software_options`` / ``domain_options`` keeps the legacy
    # free-form ``list[str]`` enrolment ``softwares`` behaviour. When
    # ``software_options`` is non-empty the course uses checkbox selection:
    #   * ``software_options``        ordered list of selectable software labels
    #                                 (mandatory ones are rendered locked/checked);
    #   * ``mandatory_softwares``     always-included, cannot be unchecked;
    #   * ``selectable_software_count`` exact number of additional options the
    #                                 student/staff must pick; null = no "Any N"
    #                                 choice (fixed course / no count rule).
    # Domain selection (Mechanical PGD courses) is validated independently:
    #   * ``domain_options``          ordered list of selectable domains;
    #   * ``mandatory_domains``       always-included domains;
    #   * ``selectable_domain_count`` exact number of domains to pick; null = none.
    #
    # Typically only courses with ``duration_months >= 3`` are configured; the
    # rules are data, never hardcoded course codes.
    # ------------------------------------------------------------------
    software_options = models.JSONField(default=list, blank=True)
    mandatory_softwares = models.JSONField(default=list, blank=True)
    selectable_software_count = models.PositiveIntegerField(null=True, blank=True, default=None)
    domain_options = models.JSONField(default=list, blank=True)
    mandatory_domains = models.JSONField(default=list, blank=True)
    selectable_domain_count = models.PositiveIntegerField(null=True, blank=True, default=None)

    def __str__(self):
        return f"{self.title} ({self.code})"

    # ----------------------------------------------------------- helpers
    @property
    def uses_software_checkbox_selection(self) -> bool:
        """True when this course has a configured software checkbox pool."""
        return bool(self.software_options)

    @property
    def uses_domain_selection(self) -> bool:
        """True when this course has a configured domain checkbox pool."""
        return bool(self.domain_options)


class Subject(BaseModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='subjects')
    code = models.CharField(max_length=50, db_index=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, null=True)

    class Meta:
        unique_together = ('course', 'code')

    def __str__(self):
        return f"{self.title} [{self.course.code}]"


class Batch(BaseModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='batches')
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='batches')
    code = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=150)
    start_date = models.DateField()
    end_date = models.DateField()
    max_capacity = models.PositiveIntegerField(default=40)
    teachers = models.ManyToManyField(
        User,
        related_name='assigned_batches',
        blank=True,
        help_text="Teachers assigned to this cohort (primary, co-teachers, or substitutes)."
    )

    def __str__(self):
        return f"Batch: {self.name} ({self.code}) - {self.branch.name}"


class CourseEnrolment(BaseModel):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('PENDING', 'Pending'),
        ('COMPLETED', 'Completed'),
        ('DROPPED', 'Dropped'),
    ]

    STATUS_ACTIVE = 'ACTIVE'
    STATUS_PENDING = 'PENDING'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_DROPPED = 'DROPPED'
    #: Statuses that occupy a live slot: not history, not soft-deleted.
    LIVE_STATUSES = (STATUS_ACTIVE, STATUS_PENDING)

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='enrolments')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='enrolments')
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='enrolments')
    enrolled_at = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    #: Software(s) taught/used for this student in this particular course enrolment
    #: (workbook heading "SOFTWARES"), e.g. ["AutoCAD", "SolidWorks"]. A JSON list
    #: of strings, not a comma-joined value. Per-enrolment rather than per-student
    #: because different courses teach different software.
    softwares = models.JSONField(default=list, blank=True)

    class Meta:
        # History is preserved: a student may hold many enrolment rows per course
        # (e.g. transferred batches, completed cohorts, dropped records), but at
        # most ONE *live* (not soft-deleted, not DROPPED/COMPLETED) enrolment per
        # student + course. A transfer closes the old row and opens a new one; it
        # never overwrites the prior batch record.
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'course'],
                condition=models.Q(is_deleted=False, status__in=['ACTIVE', 'PENDING']),
                name='uniq_live_enrolment_student_course',
            ),
        ]

    def __str__(self):
        return f"Enrolment: {self.student.username} -> {self.course.code}"


class TeacherAssignment(BaseModel):
    """Branch Admin assigns a teacher to a branch and the course(s) they teach.

    One row per (teacher, branch, course). Coexists with - and does not replace -
    batch-level assignment (``Batch.teachers``) or per-slot ``Timetable.teacher``;
    teacher visibility is the union. Soft-deleted rows are retained for audit and
    re-creatable. Existing teachers without any assignment remain valid; they
    simply have no course list here.
    """

    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='teacher_assignments')
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='teacher_assignments')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='teacher_assignments')
    assigned_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments_made',
    )
    notes = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['branch', 'course__title']
        constraints = [
            models.UniqueConstraint(
                fields=['teacher', 'branch', 'course'],
                condition=models.Q(is_deleted=False),
                name='uniq_active_teacher_branch_course',
            ),
        ]

    def __str__(self):
        return f"TeacherAssignment: {self.teacher.username} -> {self.course.code} @ {self.branch.name}"


class Timetable(BaseModel):
    DAY_CHOICES = [
        ('MONDAY', 'Monday'),
        ('TUESDAY', 'Tuesday'),
        ('WEDNESDAY', 'Wednesday'),
        ('THURSDAY', 'Thursday'),
        ('FRIDAY', 'Friday'),
        ('SATURDAY', 'Saturday'),
        ('SUNDAY', 'Sunday'),
    ]

    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='timetables')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='teaching_timetables')
    day_of_week = models.CharField(max_length=15, choices=DAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room_number = models.CharField(max_length=50, default='Room 101')

    def __str__(self):
        return f"{self.batch.name} - {self.subject.title} ({self.day_of_week} {self.start_time}-{self.end_time})"


class Lecture(BaseModel):
    timetable = models.ForeignKey(Timetable, on_delete=models.CASCADE, related_name='lectures')
    date = models.DateField(db_index=True)
    topic = models.CharField(max_length=200)
    status = models.CharField(max_length=20, default='SCHEDULED') # SCHEDULED, COMPLETED, CANCELLED
    conducted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='conducted_lectures',
        help_text="Teacher who actually conducted the lecture and marked attendance (allows substitutes)."
    )

    def __str__(self):
        return f"Lecture: {self.topic} on {self.date} [{self.timetable.batch.name}]"


class Attendance(BaseModel):
    STATUS_CHOICES = [
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
        ('LATE', 'Late'),
        ('EXCUSED', 'Excused'),
    ]

    lecture = models.ForeignKey(Lecture, on_delete=models.CASCADE, related_name='attendances')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='attendances')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PRESENT')
    remarks = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        unique_together = ('lecture', 'student')

    def __str__(self):
        return f"Attendance: {self.student.username} - {self.status} ({self.lecture.date})"


class StudyMaterial(BaseModel):
    TYPE_CHOICES = [
        ('PDF', 'PDF Document'),
        ('VIDEO', 'Video Lecture'),
        ('NOTES', 'Class Notes'),
        ('LINK', 'External Link'),
    ]

    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='materials')
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, null=True, blank=True, related_name='materials')
    title = models.CharField(max_length=200)
    material_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='PDF')
    file_url = models.URLField(max_length=500, blank=True, null=True)
    external_link = models.URLField(max_length=500, blank=True, null=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return f"StudyMaterial: {self.title} [{self.material_type}]"
