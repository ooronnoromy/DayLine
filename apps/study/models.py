from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import Owned


class FocusSession(Owned):
    """Kept as times, never as a running counter, so it survives a refresh."""

    class Kind(models.TextChoices):
        FOCUS = "focus", "Focus"
        SHORT = "short", "Short break"
        LONG = "long", "Long break"
        STOPWATCH = "stopwatch", "Stopwatch"

    kind = models.CharField(max_length=9, choices=Kind.choices, default=Kind.FOCUS)
    course = models.ForeignKey("academics.Course", models.SET_NULL, null=True, blank=True)
    task = models.ForeignKey("planner.Task", models.SET_NULL, null=True, blank=True,
                             related_name="sessions")
    project = models.ForeignKey("developer.Project", models.SET_NULL, null=True, blank=True)
    planned_seconds = models.PositiveIntegerField(default=0)  # 0 for the stopwatch
    started_at = models.DateTimeField(default=timezone.now)
    paused_at = models.DateTimeField(null=True, blank=True)
    paused_seconds = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True, blank=True)
    seconds = models.PositiveIntegerField(default=0)  # time worked, set when finished

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["user", "started_at"])]
        constraints = [models.UniqueConstraint(
            fields=["user"], condition=models.Q(finished_at=None), name="one_running_timer")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.started_at:%d %b %H:%M}"


class Deck(Owned):
    name = models.CharField(max_length=120)
    course = models.ForeignKey("academics.Course", models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Flashcard(Owned):
    deck = models.ForeignKey(Deck, models.CASCADE, related_name="cards")
    front = models.TextField("question")
    back = models.TextField("answer")
    due = models.DateField(default=timezone.localdate)
    interval = models.PositiveSmallIntegerField("days until next review", default=0,
                                                validators=[MinValueValidator(0)])
    ease = models.FloatField(default=2.5, editable=False)
    streak = models.PositiveSmallIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["due", "id"]
        indexes = [models.Index(fields=["user", "due"])]

    def __str__(self):
        return self.front[:60]


class CardReview(Owned):
    card = models.ForeignKey(Flashcard, models.CASCADE, related_name="reviews")
    quality = models.PositiveSmallIntegerField()
    interval = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["-created_at"]
