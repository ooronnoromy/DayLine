from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.accounts.models import Preferences
from apps.core.models import Owned

percent = [MinValueValidator(0), MaxValueValidator(100)]


class GradeScale(Owned):
    """The university's own grading policy, typed in by the student."""

    name = models.CharField(max_length=80)
    retake_rule = models.CharField(max_length=6, default="best", choices=[
        ("best", "Count the best attempt"), ("latest", "Count the latest attempt"),
        ("all", "Count every attempt")])

    def __str__(self):
        return self.name


class GradeBand(Owned):
    scale = models.ForeignKey(GradeScale, models.CASCADE, related_name="bands")
    letter = models.CharField(max_length=5)
    min_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=percent)
    points = models.DecimalField(max_digits=4, decimal_places=2,
                                 validators=[MinValueValidator(0), MaxValueValidator(10)])
    passing = models.BooleanField(default=True)

    class Meta:
        ordering = ["-min_percent"]
        constraints = [models.UniqueConstraint(fields=["scale", "letter"], name="letter_once")]

    def __str__(self):
        return f"{self.letter} ({self.points})"


class Semester(Owned):
    name = models.CharField(max_length=60)
    start = models.DateField()
    end = models.DateField()
    scale = models.ForeignKey(GradeScale, models.SET_NULL, null=True, blank=True,
                              verbose_name="grading scale")

    class Meta:
        ordering = ["-start"]
        constraints = [models.CheckConstraint(name="semester_order", condition=models.Q(
            end__gt=models.F("start")))]

    def __str__(self):
        return self.name

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError({"end": "The end must be after the start."})


class Course(Owned):
    semester = models.ForeignKey(Semester, models.CASCADE, related_name="courses")
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=120)
    credits = models.DecimalField(max_digits=4, decimal_places=2,
                                  validators=[MinValueValidator(0)])
    faculty = models.CharField(max_length=120, blank=True)
    faculty_contact = models.CharField(max_length=160, blank=True)
    room = models.CharField("room and building", max_length=80, blank=True)
    min_attendance = models.PositiveSmallIntegerField(
        "minimum attendance (%)", null=True, blank=True, validators=percent,
        help_text="Leave empty to use the one in Settings.")
    target_percent = models.DecimalField("target mark (%)", max_digits=5, decimal_places=2,
                                         null=True, blank=True, validators=percent)
    final_grade = models.ForeignKey(GradeBand, models.SET_NULL, null=True, blank=True)
    retake_of = models.ForeignKey("self", models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class Material(Owned):
    course = models.ForeignKey(Course, models.CASCADE, related_name="materials")
    title = models.CharField(max_length=160)
    url = models.URLField("link", blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class ClassSlot(Owned):
    course = models.ForeignKey(Course, models.CASCADE, related_name="slots")
    kind = models.CharField(max_length=8, default="class", choices=[
        ("class", "Class"), ("lab", "Lab"), ("tutorial", "Tutorial")])
    weekday = models.PositiveSmallIntegerField(choices=Preferences.WEEKDAYS)
    start = models.TimeField()
    end = models.TimeField()
    room = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["weekday", "start"]
        constraints = [models.CheckConstraint(name="slot_order", condition=models.Q(
            end__gt=models.F("start")))]

    def __str__(self):
        return f"{self.course} {self.get_weekday_display()} {self.start:%H:%M}"

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError({"end": "The end must be after the start."})


class ClassChange(Owned):
    """A cancelled class, or a makeup class on another date."""

    course = models.ForeignKey(Course, models.CASCADE, related_name="class_changes")
    slot = models.ForeignKey(ClassSlot, models.CASCADE, null=True, blank=True,
                             help_text="The class that was cancelled.")
    kind = models.CharField(max_length=9, choices=[
        ("cancelled", "Cancelled"), ("makeup", "Makeup class")])
    day = models.DateField()
    start = models.TimeField(null=True, blank=True)
    end = models.TimeField(null=True, blank=True)
    room = models.CharField(max_length=80, blank=True)
    reason = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["-day"]

    def __str__(self):
        return f"{self.course} {self.get_kind_display().lower()} on {self.day:%d %b}"

    def clean(self):
        if self.kind == "makeup" and not (self.start and self.end and self.end > self.start):
            raise ValidationError("A makeup class needs a start and a later end time.")
        if self.kind == "cancelled" and not self.slot_id:
            raise ValidationError({"slot": "Choose which class was cancelled."})
        if self.slot_id and self.course_id and self.slot.course_id != self.course_id:
            raise ValidationError({"slot": "That class belongs to another course."})


class Attendance(Owned):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        LATE = "late", "Late"
        ABSENT = "absent", "Absent"
        EXCUSED = "excused", "Excused"

    course = models.ForeignKey(Course, models.CASCADE, related_name="attendance")
    slot = models.ForeignKey(ClassSlot, models.SET_NULL, null=True, blank=True)
    day = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices)

    class Meta:
        ordering = ["-day"]
        verbose_name_plural = "attendance"
        constraints = [models.UniqueConstraint(fields=["course", "slot", "day"],
                                               name="attendance_once", nulls_distinct=False)]

    def __str__(self):
        return f"{self.course} {self.day:%d %b}: {self.get_status_display()}"


class Assignment(Owned):
    course = models.ForeignKey(Course, models.CASCADE, related_name="assignments")
    title = models.CharField(max_length=200)
    details = models.TextField(blank=True)
    due_at = models.DateTimeField("due")
    submission_url = models.URLField("submission link", blank=True)
    done = models.BooleanField("submitted", default=False)
    marks = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    out_of = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["done", "due_at"]
        indexes = [models.Index(fields=["user", "done", "due_at"])]

    def __str__(self):
        return self.title


class Exam(Owned):
    course = models.ForeignKey(Course, models.CASCADE, related_name="exams")
    kind = models.CharField(max_length=12, default="quiz", choices=[
        ("quiz", "Quiz"), ("midterm", "Midterm"), ("final", "Final"), ("lab", "Lab exam"),
        ("viva", "Viva"), ("presentation", "Presentation")])
    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField("date and time")
    minutes = models.PositiveSmallIntegerField("length (minutes)", default=60,
                                               validators=[MinValueValidator(1)])
    room = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["starts_at"]
        indexes = [models.Index(fields=["user", "starts_at"])]

    def __str__(self):
        return self.title


class SyllabusItem(Owned):
    exam = models.ForeignKey(Exam, models.CASCADE, related_name="syllabus")
    title = models.CharField(max_length=200)
    done = models.BooleanField("revised", default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Component(Owned):
    """One part of a course's mark, such as quizzes worth 20%, best 3 count."""

    course = models.ForeignKey(Course, models.CASCADE, related_name="components")
    name = models.CharField(max_length=60)
    weight = models.DecimalField("weight (%)", max_digits=5, decimal_places=2,
                                 validators=percent)
    best_of = models.PositiveSmallIntegerField(
        "count the best", null=True, blank=True, validators=[MinValueValidator(1)],
        help_text="For example 3 to count only the best 3. Empty counts all.")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.course}: {self.name}"


class Mark(Owned):
    component = models.ForeignKey(Component, models.CASCADE, related_name="marks")
    title = models.CharField(max_length=80)
    score = models.DecimalField(max_digits=6, decimal_places=2,
                                validators=[MinValueValidator(0)])
    out_of = models.DecimalField(max_digits=6, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title
