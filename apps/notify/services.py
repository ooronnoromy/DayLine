"""Reminders. Each one has a key, so it is created and sent only once."""
import json
import logging
from datetime import timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from py_vapid import VapidException
from pywebpush import WebPushException, webpush

from apps.academics.models import Assignment, Exam
from apps.accounts.models import User
from apps.core.dates import at, today
from apps.finance.models import Debt, Recurring
from apps.personal.models import Habit
from apps.planner.models import Task
from apps.planner.services import classes_between, events_between, next_date
from apps.study.models import FocusSession
from apps.study.services import elapsed, finish

from .models import Notification, PushDevice, Reminder

log = logging.getLogger("dayline")
LATE = timedelta(minutes=15)
RING_EVERY = timedelta(minutes=5)
RING_FOR = timedelta(hours=1)
STOP_SALT = "dayline.reminder.stop"
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com",
              "notify.windows.com")


def is_push_service(endpoint):
    """Only the browser makers' servers, so nobody can point this app at other addresses."""
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    return parts.scheme == "https" and port in (None, 443) and any(
        host == known or host.endswith("." + known) for known in PUSH_HOSTS)


def push(user, title, body, url, topic="", **extra):
    """`extra` goes to the service worker. A newer message replaces a waiting one of its topic."""
    if not (settings.VAPID_PRIVATE_KEY and user.preferences.push_reminders):
        return 0
    sent = 0
    for device in user.push_devices.all():
        try:
            webpush({"endpoint": device.endpoint,
                     "keys": {"p256dh": device.p256dh, "auth": device.auth}},
                    json.dumps({"title": title, "body": body, "url": url, **extra}),
                    vapid_private_key=settings.VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": settings.VAPID_CONTACT}, ttl=1800, timeout=10,
                    headers={"Urgency": "high", **({"Topic": topic} if topic else {})})
            sent += 1
        except WebPushException as error:
            if error.response is not None and error.response.status_code in (404, 410):
                device.delete()
            else:
                log.warning("A push service refused a message")
        except VapidException as error:
            log.error("Check VAPID_PRIVATE_KEY and VAPID_CONTACT: %s", error)
        except (requests.RequestException, ValueError, TypeError) as error:
            log.warning("Could not send a push message: %s", type(error).__name__)
    return sent


def notify(user, key, title, body="", url="/", **extra):
    try:
        with transaction.atomic():
            Notification.objects.create(user=user, key=key[:120], title=title[:200],
                                        body=body[:300], url=url[:200])
    except IntegrityError:
        return False
    push(user, title, body, url, **extra)
    if user.preferences.email_reminders and settings.EMAIL_CONFIGURED:
        try:
            send_mail(title, f"{body}\n\n{settings.SITE_URL}{url}", None, [user.email])
        except OSError:
            log.warning("Could not send a reminder email")
    return True


def due_reminders(user, now):
    """(key, title, body, url) for everything that should be sent at this moment."""
    def ripe(moment):
        return now - LATE < moment <= now

    def clock(moment):
        return timezone.localtime(moment).strftime("%H:%M")

    day = today()
    for task in Task.objects.mine(user).exclude(status__in=Task.CLOSED).filter(
            remind_at__lte=now, remind_at__gt=now - LATE):
        yield (f"task-{task.pk}-{task.remind_at:%Y%m%d%H%M}", task.title,
               f"Due {timezone.localtime(task.due_at):%a %d %b, %H:%M}" if task.due_at
               else "Task reminder", reverse("task", args=[task.pk]))
    for entry in classes_between(user, day, day + timedelta(days=1)):
        if ripe(entry["start"] - timedelta(minutes=30)):
            yield (f"{entry['type']}-{entry['id']}-{entry['day']}", entry["title"],
                   f"Starts at {clock(entry['start'])}. {entry['detail']}".strip(), entry["url"])
    from apps.planner.models import Event
    lead = dict(Event.objects.mine(user).exclude(remind_minutes=None).values_list(
        "pk", "remind_minutes"))
    if lead:
        for entry in events_between(user, day, day + timedelta(days=2)):
            if entry["id"] in lead and ripe(entry["start"] - timedelta(minutes=lead[entry["id"]])):
                yield (f"event-{entry['id']}-{entry['start']:%Y%m%d%H%M}", entry["title"],
                       f"Starts at {clock(entry['start'])}", reverse("my_day"))
    for days in (7, 3, 1):
        for exam in Exam.objects.mine(user).filter(starts_at__gt=now).select_related("course"):
            left = (timezone.localtime(exam.starts_at).date() - day).days
            if left == days and timezone.localtime(now).time() >= user.preferences.wake_time:
                yield (f"exam-{exam.pk}-{days}-{exam.starts_at:%Y%m%d}",
                       f"{exam.course.code} {exam.title}",
                       f"In {days} day{'s' * (days > 1)}, at {clock(exam.starts_at)}",
                       reverse("exam", args=[exam.pk]))
    for item in Assignment.objects.mine(user).filter(
            done=False, due_at__gt=now, due_at__lte=now + timedelta(hours=24)) \
            .select_related("course"):
        yield (f"assignment-{item.pk}-{item.due_at:%Y%m%d}", f"{item.course.code} {item.title}",
               f"Due {timezone.localtime(item.due_at):%a %H:%M}",
               reverse("edit", args=["assignments", item.pk]))
    for habit in Habit.objects.mine(user).exclude(remind_at=None).prefetch_related("logs"):
        if ripe(at(day, habit.remind_at)) and not any(x.day == day for x in habit.logs.all()):
            yield f"habit-{habit.pk}-{day}", habit.name, "Habit reminder", reverse("habits")
    if timezone.localtime(now).time() >= user.preferences.wake_time:
        for bill in Recurring.objects.mine(user).filter(
                active=True, next_due__lte=day + timedelta(days=3)).exclude(kind="income"):
            yield (f"bill-{bill.pk}-{bill.next_due}", f"{bill.name} payment",
                   f"{user.preferences.symbol}{bill.amount:,.2f} due "
                   f"{bill.next_due:%a %d %b}", reverse("finance"))
        for debt in Debt.objects.mine(user).filter(due__lte=day):
            if debt.returned < debt.amount:
                yield (f"debt-{debt.pk}-{debt.due}", f"{debt.get_direction_display()}",
                       f"{debt.person}: {user.preferences.symbol}"
                       f"{debt.amount - debt.returned:,.2f} was due {debt.due:%a %d %b}",
                       reverse("finance"))


def next_time(reminder, now, start=None):
    """The first time after now that a repeating reminder is due, on the student's clock."""
    local = timezone.localtime(start or reminder.at)
    day, weekend = local.date(), reminder.user.preferences.weekend
    while True:
        day = next_date(day, reminder.repeat, weekend)
        if at(day, local.time()) > now:
            return at(day, local.time())


def stop_ringing(reminder, now, missed=False):
    """Closed by the student, or given up on. A repeating reminder waits for its next time."""
    changes = {"ringing_since": None, "last_sent": None}
    if not reminder.repeat:
        changes |= {"missed": True} if missed else {"missed": False, "done_at": now}
    return Reminder.objects.filter(
        pk=reminder.pk, ringing_since=reminder.ringing_since).update(**changes)


def alarms(user, now, days=14, limit=100):
    """Every coming alarm as (reminder, time), so the phone can ring without internet."""
    end, found = now + timedelta(days=days), []
    for item in Reminder.objects.mine(user).filter(
            done_at=None, missed=False).select_related("user__preferences"):
        moment = item.at
        if moment <= now and item.repeat:
            moment = next_time(item, now)
        while now < moment and (moment < end or not item.repeat):
            found.append((item, moment))
            if not item.repeat:
                break
            moment = next_time(item, moment, moment)
    return sorted(found, key=lambda pair: pair[1])[:limit]


def close_alarm(item, moment, now):
    """The phone closed the alarm of this moment, perhaps before the server began to ring."""
    if not item.repeat:
        if item.at == moment and not item.done_at:
            Reminder.objects.filter(pk=item.pk, at=moment).update(
                done_at=now, missed=False, ringing_since=None, last_sent=None)
    elif item.ringing_since:
        if item.ringing_since < next_time(item, moment, moment):
            stop_ringing(item, now)
    elif item.at == moment:
        Reminder.objects.filter(pk=item.pk, at=moment, ringing_since=None).update(
            at=next_time(item, max(moment, now)))


def ring(user, now):
    """Start the reminders that are due, and repeat the ones nobody has closed yet."""
    made = 0
    for item in Reminder.objects.mine(user).filter(done_at=None, missed=False).filter(
            Q(at__lte=now) | ~Q(ringing_since=None)).select_related("user__preferences"):
        first = item.ringing_since is None
        if not first and now - item.ringing_since >= RING_FOR:
            stop_ringing(item, now, missed=True)
            continue
        # A little less than the pause, because the checks are not exactly a minute apart.
        if not first and now - item.last_sent < RING_EVERY - timedelta(seconds=30):
            continue
        changes = {"last_sent": now}
        if first:
            changes["ringing_since"] = now
            if item.repeat:
                changes["at"] = next_time(item, now)
        # Saved before sending. If it was closed a moment ago, nothing is sent.
        if not Reminder.objects.filter(pk=item.pk, ringing_since=item.ringing_since,
                                       last_sent=item.last_sent).update(**changes):
            continue
        since = now if first else item.ringing_since
        body, url = item.note or "Reminder", reverse("reminders")
        extra = {"topic": f"reminder-{item.pk}", "stay": True, "tag": f"reminder-{item.pk}",
                 "stop": reverse("reminder_stop", args=[signing.dumps(
                     [item.pk, since.isoformat()], salt=STOP_SALT)])}
        if first:
            made += notify(user, f"reminder-{item.pk}-{since.isoformat()}", item.title, body,
                           url, **extra)
        else:
            push(user, item.title, body, url, **extra)
    return made


def run(now=None):
    """Send everything that is due. Called every minute by Celery or run_reminders."""
    now, made = now or timezone.now(), 0
    for user in User.objects.filter(is_active=True).select_related("preferences"):
        with timezone.override(ZoneInfo(user.preferences.timezone)):
            session = FocusSession.objects.mine(user).filter(finished_at=None).first()
            if session and session.planned_seconds and not session.paused_at \
                    and elapsed(session, now) >= session.planned_seconds:
                kind = session.get_kind_display()
                finish(session)
                made += notify(user, f"timer-{session.pk}", f"{kind} is over",
                               "Time for a break." if session.kind == "focus"
                               else "Ready to start again?", reverse("focus"))
            try:
                made += ring(user, now)
                for reminder in due_reminders(user, now):
                    made += notify(user, *reminder)
            except Exception:  # one person's data must not stop everyone's reminders
                log.exception("Reminders failed for user %s", user.pk)
    return made


def forget_device(request):
    PushDevice.objects.filter(user=request.user,
                              session_key=request.session.session_key).delete()
