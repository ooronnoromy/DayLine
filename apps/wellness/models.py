from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import Owned
from apps.personal.models import MOODS


class WellnessLog(Owned):
    day = models.DateField("date")
    sleep_hours = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True,
                                      validators=[MinValueValidator(0), MaxValueValidator(24)])
    water_glasses = models.PositiveSmallIntegerField("glasses of water", null=True, blank=True)
    exercise_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(1440)])
    steps = models.PositiveIntegerField(null=True, blank=True)
    screen_minutes = models.PositiveSmallIntegerField(
        "screen time (minutes)", null=True, blank=True, validators=[MaxValueValidator(1440)])
    mood = models.PositiveSmallIntegerField(choices=MOODS, null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-day"]
        constraints = [models.UniqueConstraint(
            fields=["user", "day"], condition=models.Q(deleted_at=None),
            name="wellness_day_once")]

    def __str__(self):
        return f"{self.day:%d %B %Y}"


class WellnessGoal(Owned):
    measure = models.CharField(max_length=16, choices=[
        ("sleep_hours", "Hours of sleep"), ("water_glasses", "Glasses of water"),
        ("exercise_minutes", "Minutes of exercise"), ("steps", "Steps"),
        ("screen_minutes", "Minutes of screen time, at most")])
    amount = models.DecimalField("each day", max_digits=8, decimal_places=1,
                                 validators=[MinValueValidator(0)])

    def __str__(self):
        return self.get_measure_display()
