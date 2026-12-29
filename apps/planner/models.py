import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models

from apps.core.models import Category, Owned, Recurrence, Tag


class Priority(models.IntegerChoices):
    URGENT = 1, "Urgent"
    HIGH = 2, "High"
    MEDIUM = 3, "Medium"
    LOW = 4, "Low"


class Task(Owned):
    class Status(models.TextChoices):
        INBOX = "inbox", "Inbox"
        PLANNED = "planned", "Planned"
        DOING = "doing", "In progress"
        HOLD = "hold", "On hold"
        DONE = "done", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    CLOSED = [Status.DONE, Status.CANCELLED]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.INBOX)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices,
                                                default=Priority.MEDIUM)
    category = models.ForeignKey(Category, models.SET_NULL, null=True, blank=True)
    tags = models.ManyToManyField(Tag, blank=True)
    course = models.ForeignKey("academics.Course", models.SET_NULL, null=True, blank=True)
    project = models.ForeignKey("developer.Project", models.SET_NULL, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    due_at = models.DateTimeField("due", null=True, blank=True)
    remind_at = models.DateTimeField("reminder", null=True, blank=True)
    estimate_minutes = models.PositiveSmallIntegerField(default=30,
                                                        validators=[MaxValueValidator(1440)])
    actual_minutes = models.PositiveIntegerField(default=0)
    progress = models.PositiveSmallIntegerField("progress (%)", default=0,
                                                validators=[MaxValueValidator(100)])
    depends_on = models.ManyToManyField("self", symmetrical=False, blank=True,
                                        related_name="blocks")
    repeat = models.CharField(max_length=8, choices=Recurrence.choices, blank=True)
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    top_day = models.DateField("top priority on", null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True, editable=False)
    position = models.IntegerField(default=0, editable=False)
    client_id = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ["position", "priority", "due_at", "id"]
        indexes = [models.Index(fields=["user", "status", "due_at"]),
                   models.Index(fields=["user", "scheduled_start"]),
                   models.Index(fields=["user", "completed_at"])]
        constraints = [
            models.UniqueConstraint(fields=["user", "client_id"], name="task_sync_once"),
            models.CheckConstraint(name="task_block_order", condition=models.Q(
                scheduled_end__isnull=True) | models.Q(
                scheduled_end__gt=models.F("scheduled_start")))]

    def __str__(self):
        return self.title

    @property
    def closed(self):
        return self.status in self.CLOSED

    def clean(self):
        if self.scheduled_start and self.scheduled_end \
                and self.scheduled_end <= self.scheduled_start:
            raise ValidationError({"scheduled_end": "The end must be after the start."})


class Subtask(Owned):
    task = models.ForeignKey(Task, models.CASCADE, related_name="subtasks")
    title = models.CharField(max_length=200)
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Event(Owned):
    class Kind(models.TextChoices):
        ACTIVITY = "activity", "Activity"
        BREAK = "break", "Break"
        STUDY = "study", "Study"
        PERSONAL = "personal", "Personal"
        ACADEMIC = "academic", "Academic calendar"

    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.ACTIVITY)
    category = models.ForeignKey(Category, models.SET_NULL, null=True, blank=True)
    start = models.DateTimeField()
    end = models.DateTimeField()
    all_day = models.BooleanField(default=False)
    location = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    repeat = models.CharField(max_length=8, choices=Recurrence.choices, blank=True)
    repeat_until = models.DateField(null=True, blank=True)
    remind_minutes = models.PositiveSmallIntegerField(
        "reminder", null=True, blank=True, choices=[
            (0, "When it starts"), (5, "5 minutes before"), (10, "10 minutes before"),
            (30, "30 minutes before"), (60, "1 hour before"), (1440, "1 day before")])

    class Meta:
        ordering = ["start"]
        indexes = [models.Index(fields=["user", "start"])]
        constraints = [models.CheckConstraint(name="event_order", condition=models.Q(
            end__gt=models.F("start")))]

    def __str__(self):
        return self.title

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError({"end": "The end must be after the start."})


class EventChange(Owned):
    """One moved or cancelled date of a repeating event."""

    event = models.ForeignKey(Event, models.CASCADE, related_name="changes")
    day = models.DateField()
    cancelled = models.BooleanField(default=False)
    start = models.DateTimeField(null=True, blank=True)
    end = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "day"], name="change_once")]


class DayReview(Owned):
    day = models.DateField()
    rating = models.PositiveSmallIntegerField(null=True, blank=True, choices=[
        (1, "Hard day"), (2, "Below average"), (3, "Okay"), (4, "Good"), (5, "Great day")])
    went_well = models.TextField(blank=True)
    to_improve = models.TextField("what I would change", blank=True)
    tomorrow = models.TextField("plan for tomorrow", blank=True)

    class Meta:
        ordering = ["-day"]
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="review_once")]

    def __str__(self):
        return f"Review of {self.day:%d %b %Y}"


class DayTemplate(Owned):
    """Saved blocks: [{"title", "kind", "start": "07:00", "end": "08:00"}]"""

    name = models.CharField(max_length=80)
    blocks = models.JSONField(default=list, editable=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
