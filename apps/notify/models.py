from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import Owned, Recurrence


class Reminder(Owned):
    """Something to be reminded of. It rings again and again until it is closed."""

    title = models.CharField("remind me to", max_length=200)
    at = models.DateTimeField("when")  # for a repeating one, always the next time
    repeat = models.CharField(max_length=8, blank=True, default="", choices=Recurrence.choices)
    note = models.CharField(max_length=300, blank=True)
    ringing_since = models.DateTimeField(null=True, blank=True, editable=False)
    last_sent = models.DateTimeField(null=True, blank=True, editable=False)
    done_at = models.DateTimeField(null=True, blank=True, editable=False)
    missed = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["user", "at"])]

    def __str__(self):
        return self.title

    def clean(self):
        if not self.at or self.at >= timezone.now() - timedelta(minutes=1):
            return
        if not Reminder.objects.filter(pk=self.pk, at=self.at).exists():
            raise ValidationError({"at": "This time has already passed."})


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE,
                             related_name="notifications")
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=200, default="/")
    key = models.CharField(max_length=120)  # the same reminder is only ever made once
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="notify_once")]
        indexes = [models.Index(fields=["user", "read_at"])]


class PushDevice(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE,
                             related_name="push_devices")
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    session_key = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)
