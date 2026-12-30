"""What happens when records are saved, finished, deleted or restored."""
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from .models import Activity, Version


def record(obj, action):
    Activity.objects.create(user_id=obj.user_id, label=str(obj)[:200], action=action[:200],
                            content_type=ContentType.objects.get_for_model(obj),
                            object_id=obj.pk)


def history(obj, limit=30):
    return Activity.objects.filter(content_type=ContentType.objects.get_for_model(obj),
                                   object_id=obj.pk, user_id=obj.user_id)[:limit]


def versions(obj):
    return Version.objects.of(obj.user).filter(
        content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)


def keep_version(obj, title, body, gap_minutes=0):
    """Store the text as it was. With a gap, autosave does not make a copy every time."""
    latest = versions(obj).first()
    if latest and (latest.body == body and latest.title == title or gap_minutes and
                   latest.created_at > timezone.now() - timezone.timedelta(minutes=gap_minutes)):
        return
    Version.objects.create(user_id=obj.user_id, title=title, body=body, object_id=obj.pk,
                           content_type=ContentType.objects.get_for_model(obj))
    stale = versions(obj).values_list("pk", flat=True)[50:]
    Version.objects.filter(pk__in=list(stale)).delete()


@transaction.atomic
def save_form(form):
    """Save any module's form, with the extra steps some records need."""
    from apps.developer.models import Snippet
    from apps.notify.models import Reminder
    from apps.personal.models import Goal
    from apps.planner.models import Task
    from apps.planner.services import finish_task
    from apps.study.models import FocusSession

    obj = form.instance
    is_new = obj.pk is None
    old = None if is_new else type(obj).objects.get(pk=obj.pk)
    if isinstance(obj, FocusSession):
        if obj.finished_at:
            obj.seconds = max(0, int((obj.finished_at - obj.started_at).total_seconds())
                              - obj.paused_seconds)
    if isinstance(obj, Goal):
        obj.completed_at = (obj.completed_at or timezone.now()) if obj.done else None
    if isinstance(obj, Reminder) and old and old.at != obj.at:  # a new time starts it again
        obj.ringing_since = obj.last_sent = obj.done_at = None
        obj.missed = False
    obj = form.save()
    if isinstance(obj, Snippet) and old and (old.code != obj.code or old.title != obj.title):
        keep_version(obj, old.title, old.code)
    if isinstance(obj, Task):
        if obj.status == Task.Status.DONE and not obj.completed_at:
            finish_task(obj)
        elif obj.status != Task.Status.DONE and obj.completed_at:
            obj.completed_at = None
            obj.save(update_fields=["completed_at"])
    if is_new:
        record(obj, "Created")
    elif form.changed_data:
        names = [str(form.fields[n].label or n).lower() for n in form.changed_data
                 if n in form.fields]
        record(obj, "Changed " + ", ".join(names))
    return obj
