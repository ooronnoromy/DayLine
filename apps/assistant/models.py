from django.db import models

from apps.core.models import Owned


class Proposal(Owned):
    """Suggested changes. Nothing happens until the student applies them."""

    command = models.CharField(max_length=500)
    summary = models.TextField(blank=True)
    source = models.CharField(max_length=5, default="rules", choices=[
        ("rules", "Built-in rules"), ("ai", "AI provider")])
    actions = models.JSONField(default=list)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
