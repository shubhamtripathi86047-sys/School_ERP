from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Named(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        abstract = True
        ordering = ["name"]

    def __str__(self):
        return self.name


class AcademicYear(Named):
    admissions_open = models.BooleanField(default=False)
    starts_on = models.DateField()
    ends_on = models.DateField()

    class Meta(Named.Meta):
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="year_dates_ordered"),
        ]


class Grade(Named):
    class Meta(Named.Meta):
        verbose_name = "class"
        verbose_name_plural = "classes"


class Section(models.Model):
    grade = models.ForeignKey(Grade, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["grade__name", "name"]
        constraints = [models.UniqueConstraint(fields=["grade", "name"], name="unique_class_section")]

    def __str__(self):
        return f"{self.grade} {self.name}".strip()


class Subject(Named):
    pass


class Staff(models.Model):
    class Role(models.TextChoices):
        TEACHER = "teacher", "Teacher"
        ACCOUNTANT = "accountant", "Accountant"
        ADMIN = "admin", "Administrator"
        SUPPORT = "support", "Support staff"

    name = models.CharField(max_length=100)
    employee_number = models.CharField(max_length=100, unique=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=20, choices=Role.choices)
    phone = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.name


class Student(models.Model):
    name = models.CharField(max_length=100)
    admission = models.CharField(max_length=100, unique=True)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    date_of_birth = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return f"{self.name} ({self.admission})"


class Guardian(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="guardian")
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "year"], name="unique_student_year")]

    def __str__(self):
        return f"{self.student} / {self.year}"


class TeachingAssignment(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["staff", "section", "subject", "year"], name="unique_teaching_assignment"),
        ]

    def __str__(self):
        return f"{self.subject} / {self.section} / {self.staff}"


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "Present"
        ABSENT = "Absent"
        LATE = "Late"

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        FACE = "face", "Face check-in"

    source = models.CharField(max_length=6, choices=Source.choices, default=Source.MANUAL)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    day = models.DateField(db_index=True)
    status = models.CharField(max_length=7, choices=Status.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "day"], name="unique_student_day")]

    def __str__(self):
        return f"{self.student} / {self.day}"


class FeeCharge(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    amount = models.PositiveIntegerField(help_text="Amount in paise", validators=[MinValueValidator(1)])
    due = models.DateField()

    class Meta:
        ordering = ["due", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_fee_amount")]

    @property
    def rupees(self):
        return self.amount / 100

    def __str__(self):
        return f"{self.title} / {self.student}"


class FeePayment(models.Model):
    charge = models.OneToOneField(FeeCharge, on_delete=models.PROTECT, related_name="payment")
    paid_at = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return str(self.charge)


class Exam(models.Model):
    title = models.CharField(max_length=100)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    day = models.DateField()
    maximum_marks = models.PositiveSmallIntegerField(default=100, validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["day", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(maximum_marks__gt=0), name="positive_maximum_marks")]

    def __str__(self):
        return f"{self.title} / {self.subject} / {self.section}"


class ExamResult(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.PROTECT)
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    marks = models.PositiveSmallIntegerField()
    published = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["exam", "student"], name="unique_exam_student")]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.exam_id and self.student_id and self.student.section_id != self.exam.section_id:
            enrolled = Enrollment.objects.filter(
                student_id=self.student_id, section_id=self.exam.section_id,
                year__starts_on__lte=self.exam.day, year__ends_on__gte=self.exam.day,
            ).exists()
            if not enrolled:
                raise ValidationError({"student": "Select a student from the exam section."})
        if self.exam_id and self.marks is not None and self.marks > self.exam.maximum_marks:
            raise ValidationError({"marks": "Marks cannot exceed the exam maximum."})

    def __str__(self):
        return f"{self.student} / {self.exam}"

class Term(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    starts_on = models.DateField()
    ends_on = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["year", "name"], name="unique_term_in_year"),
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="term_dates_ordered"),
        ]

    def __str__(self):
        return f"{self.name} / {self.year}"


class AdmissionApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        ENROLLED = "enrolled", "Enrolled"

    applicant = models.CharField(max_length=100)
    guardian_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    birth_date = models.DateField(null=True, blank=True)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    student = models.OneToOneField(Student, null=True, blank=True, on_delete=models.PROTECT)
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.applicant


class PortalAccess(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    relationship = models.CharField(max_length=30, choices=[("student", "Student"), ("guardian", "Guardian")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "student"], name="unique_portal_access")]

    def __str__(self):
        return f"{self.user} / {self.student}"


class Classroom(Named):
    pass


class TimetableEntry(models.Model):
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT)
    classroom = models.ForeignKey(Classroom, on_delete=models.PROTECT)
    weekday = models.PositiveSmallIntegerField(choices=list(enumerate(
        ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], 1,
    )))
    starts_at = models.TimeField()
    ends_at = models.TimeField()

    class Meta:
        ordering = ["weekday", "starts_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="period_times_ordered"),
            models.CheckConstraint(condition=models.Q(weekday__range=(1, 7)), name="valid_period_weekday"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if not all((self.assignment_id, self.classroom_id, self.weekday, self.starts_at, self.ends_at)):
            return
        overlap = type(self).objects.filter(
            weekday=self.weekday, starts_at__lt=self.ends_at, ends_at__gt=self.starts_at,
            assignment__year_id=self.assignment.year_id,
        ).exclude(pk=self.pk)
        if overlap.filter(models.Q(classroom_id=self.classroom_id) |
                          models.Q(assignment__section_id=self.assignment.section_id) |
                          models.Q(assignment__staff_id=self.assignment.staff_id)).exists():
            raise ValidationError("The room, class or teacher is already scheduled at this time.")

    def __str__(self):
        return f"{self.get_weekday_display()} {self.starts_at} / {self.assignment}"


class Homework(models.Model):
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    instructions = models.TextField()
    due = models.DateField()

    def __str__(self):
        return self.title


class HomeworkSubmission(models.Model):
    homework = models.ForeignKey(Homework, on_delete=models.PROTECT)
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    response = models.TextField()
    submitted_at = models.DateTimeField(auto_now=True)
    feedback = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["homework", "student"], name="unique_homework_submission")]

    def __str__(self):
        return f"{self.homework} / {self.student}"


class FeePlan(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    due = models.DateField()
    amount = models.PositiveIntegerField(validators=[MinValueValidator(1)], help_text="Amount in paise")

    def __str__(self):
        return f"{self.title} / {self.section}"


class FeeAssessment(models.Model):
    plan = models.ForeignKey(FeePlan, on_delete=models.PROTECT)
    charge = models.OneToOneField(FeeCharge, on_delete=models.PROTECT)
    student = models.ForeignKey(Student, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "student"], name="unique_plan_assessment")]

    def __str__(self):
        return str(self.charge)


class ExpenseCategory(Named):
    class Meta(Named.Meta):
        verbose_name_plural = "expense categories"


class Expense(models.Model):
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    amount = models.PositiveIntegerField(validators=[MinValueValidator(1)], help_text="Amount in paise")
    day = models.DateField()
    reference = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.title


class Department(Named):
    pass


class StaffEmployment(models.Model):
    staff = models.OneToOneField(Staff, on_delete=models.PROTECT)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    designation = models.CharField(max_length=100)
    joined = models.DateField()
    monthly_base = models.PositiveIntegerField(help_text="Monthly base in paise")

    def __str__(self):
        return str(self.staff)


class StaffLeave(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT)
    starts_on = models.DateField()
    ends_on = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=[
        ("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"),
    ], default="pending")

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="leave_dates_ordered")]

    def __str__(self):
        return f"{self.staff} / {self.starts_on}"


class Payslip(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT)
    month = models.DateField(help_text="Use the first day of the payroll month.")
    base = models.PositiveIntegerField(help_text="Paise")
    allowance = models.PositiveIntegerField(default=0, help_text="Paise")
    deduction = models.PositiveIntegerField(default=0, help_text="Paise")
    paid_on = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["staff", "month"], name="unique_staff_pay_month"),
            models.CheckConstraint(condition=models.Q(deduction__lte=models.F("base") + models.F("allowance")), name="nonnegative_net_pay"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.month and self.month.day != 1:
            raise ValidationError({"month": "Use the first day of the month."})

    @property
    def net(self):
        return self.base + self.allowance - self.deduction

    def __str__(self):
        return f"{self.staff} / {self.month:%Y-%m}"


class Book(models.Model):
    title = models.CharField(max_length=150)
    author = models.CharField(max_length=100)
    isbn = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.title


class BookCopy(models.Model):
    book = models.ForeignKey(Book, on_delete=models.PROTECT)
    barcode = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return f"{self.barcode} / {self.book}"


class BookLoan(models.Model):
    copy = models.ForeignKey(BookCopy, on_delete=models.PROTECT)
    borrower = models.ForeignKey(Student, on_delete=models.PROTECT)
    active_copy = models.OneToOneField(BookCopy, null=True, on_delete=models.PROTECT, editable=False, related_name="active_loan")
    issued = models.DateField()
    due = models.DateField()
    returned = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(due__gte=models.F("issued")), name="loan_due_after_issue"),
            models.CheckConstraint(condition=models.Q(returned__isnull=True) | models.Q(returned__gte=models.F("issued")), name="loan_return_after_issue"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.copy_id and self.returned is None and type(self).objects.filter(active_copy_id=self.copy_id).exclude(pk=self.pk).exists():
            raise ValidationError({"copy": "This copy is already on loan."})

    def save(self, *args, **kwargs):
        self.active_copy_id = self.copy_id if self.returned is None else None
        if kwargs.get("update_fields") and {"copy", "copy_id", "returned"}.intersection(kwargs["update_fields"]):
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"active_copy"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.copy} / {self.borrower}"


class TransportRoute(Named):
    pass


class Vehicle(models.Model):
    registration = models.CharField(max_length=30, unique=True)
    seats = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    driver = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.PROTECT)

    def __str__(self):
        return self.registration


class RouteStop(models.Model):
    route = models.ForeignKey(TransportRoute, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    sequence = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    pickup_time = models.TimeField()

    class Meta:
        ordering = ["route", "sequence"]
        constraints = [models.UniqueConstraint(fields=["route", "sequence"], name="unique_route_stop_order")]

    def __str__(self):
        return f"{self.route} / {self.name}"


class TransportAllocation(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    stop = models.ForeignKey(RouteStop, on_delete=models.PROTECT)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "year"], name="unique_transport_in_year")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.vehicle_id and self.year_id and type(self).objects.filter(
            vehicle_id=self.vehicle_id, year_id=self.year_id,
        ).exclude(pk=self.pk).count() >= self.vehicle.seats:
            raise ValidationError({"vehicle": "This vehicle is at capacity for the academic year."})

    def __str__(self):
        return f"{self.student} / {self.stop}"


class Hostel(Named):
    pass


class HostelRoom(models.Model):
    hostel = models.ForeignKey(Hostel, on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    beds = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hostel", "number"], name="unique_hostel_room")]

    def __str__(self):
        return f"{self.hostel} / {self.number}"


class HostelAllocation(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    room = models.ForeignKey(HostelRoom, on_delete=models.PROTECT)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    bed = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "year"], name="unique_hostel_student_year"),
            models.UniqueConstraint(fields=["room", "year", "bed"], name="unique_hostel_bed_year"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.room_id and self.bed is not None and self.bed > self.room.beds:
            raise ValidationError({"bed": "Bed number exceeds room capacity."})

    def __str__(self):
        return f"{self.student} / {self.room}, bed {self.bed}"


class Supplier(Named):
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=100, blank=True)


class InventoryItem(models.Model):
    name = models.CharField(max_length=100)
    sku = models.CharField(max_length=50, unique=True)
    reorder_level = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.name} ({self.sku})"


class StockMovement(models.Model):
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="movements")
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT)
    quantity = models.IntegerField(help_text="Positive for receipt, negative for issue.")
    day = models.DateField()
    reference = models.CharField(max_length=100)

    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(quantity=0), name="nonzero_stock_movement")]

    def __str__(self):
        return f"{self.item} / {self.quantity:+d}"


class Announcement(models.Model):
    title = models.CharField(max_length=150)
    body = models.TextField()
    section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.PROTECT, help_text="Leave empty for all classes.")
    published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class SchoolEvent(models.Model):
    title = models.CharField(max_length=150)
    day = models.DateField()
    location = models.CharField(max_length=100, blank=True)
    details = models.TextField(blank=True)

    def __str__(self):
        return self.title


class DisciplineIncident(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    reported_by = models.ForeignKey(Staff, on_delete=models.PROTECT)
    day = models.DateField()
    description = models.TextField()
    resolution = models.TextField(blank=True)

    def __str__(self):
        return f"{self.student} / {self.day}"


class StudentCertificate(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    number = models.CharField(max_length=50, unique=True)
    kind = models.CharField(max_length=30, choices=[
        ("bonafide", "Bonafide certificate"), ("transfer", "Transfer certificate"),
        ("completion", "Completion certificate"),
    ])
    issued = models.DateField()
    remarks = models.TextField(blank=True)

    def __str__(self):
        return f"{self.number} / {self.student}"


class VisitorEntry(models.Model):
    visitor = models.CharField(max_length=100)
    purpose = models.CharField(max_length=150)
    host = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.PROTECT)
    entered_at = models.DateTimeField(auto_now_add=True)
    exited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(exited_at__isnull=True) | models.Q(exited_at__gte=models.F("entered_at")), name="visitor_exit_after_entry")]

    def __str__(self):
        return self.visitor




class StaffAttendance(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT)
    day = models.DateField()
    status = models.CharField(max_length=7, choices=Attendance.Status.choices)
    remarks = models.CharField(max_length=150, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["staff", "day"], name="unique_staff_attendance_day")]

    def __str__(self):
        return f"{self.staff} / {self.day}"


class PayrollRun(models.Model):
    month = models.DateField(unique=True, help_text="Use the first day of the payroll month.")

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.month and self.month.day != 1:
            raise ValidationError({"month": "Use the first day of the month."})

    def __str__(self):
        return f"{self.month:%Y-%m}"



class FaceProfile(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="face_profile")
    template = models.BinaryField(editable=False)
    consent_reference = models.CharField(max_length=100)
    enrolled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    enrolled_at = models.DateTimeField(auto_now=True)
    expires_on = models.DateField(db_index=True)

    class Meta:
        default_permissions = ("add", "delete", "view")
        permissions = [("mark_face_attendance", "Can operate the face attendance kiosk")]


class CurriculumUnit(models.Model):
    teaching_assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT)
    title = models.CharField(max_length=150)
    sequence = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    learning_outcomes = models.TextField()
    resource_url = models.URLField(blank=True)
    published = models.BooleanField(default=False)

    class Meta:
        ordering = ["sequence", "id"]
        constraints = [
            models.UniqueConstraint(fields=["teaching_assignment", "sequence"], name="unique_curriculum_sequence"),
        ]

    def __str__(self):
        return self.title


class Coursework(models.Model):
    teaching_assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT)
    term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.PROTECT)
    curriculum_unit = models.ForeignKey(CurriculumUnit, null=True, blank=True, on_delete=models.PROTECT)
    title = models.CharField(max_length=150)
    instructions = models.TextField(blank=True)
    due = models.DateField()
    maximum = models.DecimalField(max_digits=7, decimal_places=2, validators=[MinValueValidator(1)])
    published = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "coursework"
        ordering = ["-due", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(maximum__gte=1), name="coursework_positive_maximum")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.teaching_assignment_id and self.due:
            year = self.teaching_assignment.year
            if not year.starts_on <= self.due <= year.ends_on:
                raise ValidationError({"due": "Choose a date in the teaching assignment's academic year."})
            if self.term_id and (self.term.year_id != year.pk or not self.term.starts_on <= self.due <= self.term.ends_on):
                raise ValidationError({"term": "Choose a term in this academic year that contains the due date."})
            if self.curriculum_unit_id and self.curriculum_unit.teaching_assignment_id != self.teaching_assignment_id:
                raise ValidationError({"curriculum_unit": "Choose a curriculum unit from this class."})

    def __str__(self):
        return self.title


class CourseworkScore(models.Model):
    class Status(models.TextChoices):
        GRADED = "graded", "Graded"
        MISSING = "missing", "Missing"
        EXCUSED = "excused", "Excused"

    coursework = models.ForeignKey(Coursework, on_delete=models.CASCADE, related_name="scores")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT)
    status = models.CharField(max_length=7, choices=Status.choices)
    points = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    feedback = models.CharField(max_length=250, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["coursework", "enrollment"], name="unique_coursework_score"),
            models.CheckConstraint(
                condition=(models.Q(status="graded", points__isnull=False, points__gte=0) |
                           models.Q(status__in=["missing", "excused"], points__isnull=True)),
                name="valid_coursework_score",
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.coursework_id and self.enrollment_id:
            assignment = self.coursework.teaching_assignment
            if (self.enrollment.year_id, self.enrollment.section_id) != (assignment.year_id, assignment.section_id):
                raise ValidationError({"enrollment": "Choose a student on this class roster."})
            if self.points is not None and self.points > self.coursework.maximum:
                raise ValidationError({"points": "Points exceed the coursework maximum."})

    def __str__(self):
        return f"{self.coursework} / {self.enrollment.student}"


class PeriodAttendance(models.Model):
    period = models.ForeignKey(TimetableEntry, on_delete=models.PROTECT)
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT)
    day = models.DateField(db_index=True)
    status = models.CharField(max_length=7, choices=Attendance.Status.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["period", "enrollment", "day"], name="unique_period_attendance")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if not (self.period_id and self.enrollment_id and self.day):
            return
        assignment, year = self.period.assignment, self.period.assignment.year
        if (self.enrollment.year_id, self.enrollment.section_id) != (year.pk, assignment.section_id):
            raise ValidationError({"enrollment": "Choose a student on this period roster."})
        if self.day.isoweekday() != self.period.weekday or not year.starts_on <= self.day <= year.ends_on:
            raise ValidationError({"day": "Choose a school date on which this period is scheduled."})

    def __str__(self):
        return f"{self.enrollment.student} / {self.day} / {self.period}"


class ReenrollmentRequest(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT)
    target_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    target_section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.PROTECT)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=[
        ("pending", "Pending"), ("approved", "Approved"), ("declined", "Declined"),
    ], default="pending")
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "re-enrollment request"
        verbose_name_plural = "re-enrollment requests"
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "target_year"], name="unique_reenrollment_request"),
        ]

    def __str__(self):
        return f"{self.enrollment.student} / {self.target_year}"


class FamilyRequest(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    subject = models.CharField(max_length=120)
    message = models.TextField(max_length=2000)
    response = models.TextField(max_length=2000, blank=True)
    closed = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.subject


class StudentSupportPlan(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT)
    owner = models.ForeignKey(Staff, on_delete=models.PROTECT)
    area = models.CharField(max_length=20, choices=[
        ("attendance", "Attendance"), ("academic", "Academic"), ("wellbeing", "Wellbeing"),
    ])
    tier = models.PositiveSmallIntegerField(choices=[(1, "Universal"), (2, "Targeted"), (3, "Intensive")])
    goal = models.TextField()
    review_on = models.DateField()
    closed = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.enrollment.student} / {self.get_area_display()}"


class SupportReview(models.Model):
    plan = models.ForeignKey(StudentSupportPlan, on_delete=models.PROTECT, related_name="reviews")
    reviewed_on = models.DateField()
    progress = models.TextField()

    def __str__(self):
        return f"{self.plan} / {self.reviewed_on}"


class CareerGoal(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    pathway = models.CharField(max_length=20, choices=[
        ("higher_education", "Higher education"), ("vocational", "Vocational training"), ("employment", "Employment"),
    ])
    next_step = models.TextField(max_length=2000)
    target_date = models.DateField(null=True, blank=True)
    completed = models.BooleanField(default=False)

    def __str__(self):
        return self.title
