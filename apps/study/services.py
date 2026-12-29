from datetime import timedelta

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.dates import day_bounds
from apps.planner.models import Task

from .models import CardReview, FocusSession

WORK = [FocusSession.Kind.FOCUS, FocusSession.Kind.STOPWATCH]


def elapsed(session, now=None):
    """Seconds worked so far, without pauses."""
    end = session.finished_at or session.paused_at or now or timezone.now()
    return max(0, int((end - session.started_at).total_seconds()) - session.paused_seconds)


def running(user):
    """The current timer. One that ran out while the page was closed is finished here."""
    session = FocusSession.objects.mine(user).filter(finished_at=None).select_related(
        "course", "task").first()
    if session and session.planned_seconds and not session.paused_at \
            and elapsed(session) >= session.planned_seconds:
        finish(session)
        return None
    return session


@transaction.atomic
def finish(session):
    session = FocusSession.objects.select_for_update().get(pk=session.pk)
    if session.finished_at:
        return session
    worked = elapsed(session)
    if session.planned_seconds:
        worked = min(worked, session.planned_seconds)
    session.finished_at = session.started_at + timedelta(seconds=worked + session.paused_seconds)
    session.paused_at, session.seconds = None, worked
    if worked < 60:  # a wrong tap is not a study session
        session.delete()
        return None
    session.save()
    if session.task_id and session.kind in WORK:
        Task.objects.filter(pk=session.task_id).update(
            actual_minutes=F("actual_minutes") + round(worked / 60))
    return session


def study_minutes(user, first, last):
    begin, finish_ = day_bounds(first, last)
    return (FocusSession.objects.mine(user).filter(
        kind__in=WORK, started_at__gte=begin, started_at__lt=finish_)
        .aggregate(total=Sum("seconds"))["total"] or 0) // 60


def minutes_by_day(user, first, last):
    begin, finish_ = day_bounds(first, last)
    found = {}
    for start, seconds in FocusSession.objects.mine(user).filter(
            kind__in=WORK, started_at__gte=begin, started_at__lt=finish_).values_list(
            "started_at", "seconds"):
        day = timezone.localtime(start).date()
        found[day] = found.get(day, 0) + seconds
    return {day: seconds // 60 for day, seconds in found.items() if seconds >= 60}


# ---------- spaced repetition (SM-2) ----------

QUALITY = {"again": 1, "hard": 3, "good": 4, "easy": 5}


@transaction.atomic
def review(card, answer):
    """Set when a card comes back. Forgotten cards return tomorrow; known ones wait longer."""
    quality = QUALITY[answer]
    if quality < 3:
        card.streak, card.interval = 0, 1
    else:
        card.streak += 1
        if card.streak == 1:
            card.interval = {3: 1, 4: 1, 5: 3}[quality]
        elif card.streak == 2:
            card.interval = {3: 3, 4: 6, 5: 8}[quality]
        else:
            card.interval = min(3650, max(card.interval + 1, round(
                card.interval * (1.2 if quality == 3 else card.ease))))
    card.ease = max(1.3, card.ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    card.due = timezone.localdate() + timedelta(days=card.interval)
    card.save()
    CardReview.objects.create(user=card.user, card=card, quality=quality, interval=card.interval)
    return card
