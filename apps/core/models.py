from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone


def parent_paths(model, prefix=""):
    """Filter prefixes for every record this one cannot exist without."""
    paths = []
    for item in model._meta.concrete_fields:
        parent = item.related_model
        if item.many_to_one and not item.null and issubclass(parent, Owned):
            path = f"{prefix}{item.name}__"
            paths += [path, *parent_paths(parent, path)]
    return paths


class OwnedQuerySet(models.QuerySet):
    def mine(self, user):
        """This student's records, without archived and deleted ones.

        A record inside something archived or deleted, such as an assignment of an old
        course, is hidden with it.
        """
        hidden = {f"{path}{name}": value for path in parent_paths(self.model)
                  for name, value in (("deleted_at", None), ("archived", False))}
        return self.filter(user=user, deleted_at=None, archived=False, **hidden)

    def of(self, user):
        return self.filter(user=user)


class Owned(models.Model):
    """Base for every personal record: one owner, timestamps, archive and undo."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+",
                             editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    archived = models.BooleanField(default=False, editable=False)
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        abstract = True

    def soft_delete(self):
        self.deleted_at = timezone.now()
        self.save(update_fields=["deleted_at", "updated_at"])


class Recurrence(models.TextChoices):
    NONE = "", "Does not repeat"
    DAILY = "daily", "Every day"
    WEEKDAYS = "weekdays", "Every working day"
    WEEKLY = "weekly", "Every week"
    BIWEEKLY = "biweekly", "Every 2 weeks"
    MONTHLY = "monthly", "Every month"


class Tag(Owned):
    name = models.CharField(max_length=40)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="tag_once")]

    def __str__(self):
        return self.name


class Category(Owned):
    name = models.CharField(max_length=40)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="category_once")]

    def __str__(self):
        return self.name


def upload_path(instance, filename):
    import uuid
    from pathlib import Path
    return f"{instance.user_id}/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class Attachment(Owned):
    content_type = models.ForeignKey(ContentType, models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    target = GenericForeignKey()
    file = models.FileField(upload_to=upload_path)
    name = models.CharField(max_length=200)
    size = models.PositiveIntegerField()

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.name


class Version(Owned):
    """An earlier copy of a note or snippet."""

    content_type = models.ForeignKey(ContentType, models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]


class Activity(models.Model):
    """What changed and when. Shown as task history."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    content_type = models.ForeignKey(ContentType, models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    label = models.CharField(max_length=200)
    action = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"]),
                   models.Index(fields=["content_type", "object_id"])]
