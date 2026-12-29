from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import Owned

MOODS = [(1, "Low"), (2, "Down"), (3, "Okay"), (4, "Good"), (5, "Great")]


class Habit(Owned):
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=5, default="build", choices=[
        ("build", "Do it"), ("avoid", "Avoid it")])
    frequency = models.CharField(max_length=6, default="daily", choices=[
        ("daily", "Every day"), ("weekly", "Some days a week")])
    times_per_week = models.PositiveSmallIntegerField(
        "days a week", default=3, validators=[MinValueValidator(1), MaxValueValidator(7)],
        help_text="Used when it is some days a week.")
    target = models.DecimalField("daily target", max_digits=8, decimal_places=2,
                                 default=Decimal(1),
                                 validators=[MinValueValidator(Decimal("0.01"))],
                                 help_text="1 for a simple yes or no, or an amount such as 8.")
    unit = models.CharField(max_length=20, blank=True, help_text="Such as glasses or minutes.")
    remind_at = models.TimeField("reminder", null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class HabitLog(Owned):
    habit = models.ForeignKey(Habit, models.CASCADE, related_name="logs")
    day = models.DateField()
    amount = models.DecimalField(max_digits=8, decimal_places=2,
                                 validators=[MinValueValidator(0)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["habit", "day"], name="habit_day_once")]


class Goal(Owned):
    title = models.CharField(max_length=200)
    horizon = models.CharField("time frame", max_length=8, default="monthly", choices=[
        ("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"),
        ("semester", "Semester"), ("yearly", "Yearly"), ("career", "Long-term career")])
    description = models.TextField(blank=True)
    target_date = models.DateField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(
        "progress (%)", default=0, validators=[MaxValueValidator(100)],
        help_text="Worked out for you when the goal has milestones or linked tasks.")
    tasks = models.ManyToManyField("planner.Task", blank=True)
    habits = models.ManyToManyField(Habit, blank=True)
    done = models.BooleanField("achieved", default=False)
    completed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["done", "target_date", "id"]

    def __str__(self):
        return self.title


class GoalStep(Owned):
    goal = models.ForeignKey(Goal, models.CASCADE, related_name="steps")
    title = models.CharField("milestone", max_length=200)
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Note(Owned):
    title = models.CharField(max_length=200, default="Untitled")
    body = models.TextField(blank=True)  # Markdown
    parent = models.ForeignKey("self", models.SET_NULL, null=True, blank=True,
                               related_name="children", verbose_name="inside page")
    course = models.ForeignKey("academics.Course", models.SET_NULL, null=True, blank=True)
    pinned = models.BooleanField(default=False)
    favourite = models.BooleanField(default=False)

    class Meta:
        ordering = ["-pinned", "-updated_at"]

    def __str__(self):
        return self.title


class JournalEntry(Owned):
    day = models.DateField()
    mood = models.PositiveSmallIntegerField(choices=MOODS, null=True, blank=True)
    diary = models.TextField(blank=True)
    gratitude = models.TextField("grateful for", blank=True)
    achievements = models.TextField(blank=True)
    challenges = models.TextField(blank=True)
    lessons = models.TextField("lessons learned", blank=True)
    intentions = models.TextField("intentions for tomorrow", blank=True)

    class Meta:
        ordering = ["-day"]
        verbose_name_plural = "journal entries"
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="journal_day_once")]

    def __str__(self):
        return f"{self.day:%d %B %Y}"
