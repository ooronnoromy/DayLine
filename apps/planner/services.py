"""Everything that puts time on the calendar, and the rule-based day planner."""
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Assignment, ClassChange, ClassSlot, Exam
from apps.core.dates import at, day_bounds, span
from apps.core.models import Recurrence

from .models import Event, Subtask, Task


def next_date(day, repeat, weekend=()):
    if repeat == Recurrence.DAILY:
        return day + timedelta(days=1)
    if repeat == Recurrence.WEEKDAYS:
        for step in range(1, 9):
            if (day + timedelta(days=step)).weekday() not in weekend:
                return day + timedelta(days=step)
        return day + timedelta(days=1)
    if repeat == Recurrence.WEEKLY:
        return day + timedelta(weeks=1)
    if repeat == Recurrence.BIWEEKLY:
        return day + timedelta(weeks=2)
    if repeat == Recurrence.MONTHLY:
        return day + relativedelta(months=1)
    return None


def repeats_on(event, day, first, weekend):
    """Does a repeating event that began on `first` happen on `day`?"""
    if day < first or event.repeat_until and day > event.repeat_until:
        return False
    gap = (day - first).days
    if event.repeat == Recurrence.DAILY:
        return True
    if event.repeat == Recurrence.WEEKDAYS:
        return day.weekday() not in weekend or day == first
    if event.repeat == Recurrence.WEEKLY:
        return gap % 7 == 0
    if event.repeat == Recurrence.BIWEEKLY:
        return gap % 14 == 0
    if event.repeat == Recurrence.MONTHLY:
        months = (day.year - first.year) * 12 + day.month - first.month
        return first + relativedelta(months=months) == day
    return day == first


def _entry(kind, obj, title, start, end, **extra):
    return {"type": kind, "id": obj.pk, "title": title, "start": start, "end": end,
            "all_day": False, "movable": False, "busy": True, "day": None, "detail": "",
            "done": False, "group": kind, **extra}


def classes_between(user, first, last):
    """Classes from the weekly routine, minus cancelled ones, plus makeup classes."""
    slots = list(ClassSlot.objects.mine(user).filter(
        course__archived=False, course__deleted_at=None, course__semester__deleted_at=None)
        .select_related("course__semester"))
    changes = list(ClassChange.objects.mine(user).filter(day__range=(first, last),
                                                         course__deleted_at=None)
                   .select_related("course"))
    cancelled = {(c.slot_id, c.day) for c in changes if c.kind == "cancelled"}
    found = []
    for day in span(first, last):
        for slot in slots:
            semester = slot.course.semester
            if slot.weekday == day.weekday() and semester.start <= day <= semester.end \
                    and (slot.pk, day) not in cancelled:
                found.append(_entry(
                    "class", slot, f"{slot.course.code} {slot.get_kind_display().lower()}",
                    at(day, slot.start), at(day, slot.end), day=day,
                    detail=slot.room or slot.course.room, course=slot.course,
                    url=reverse("course", args=[slot.course_id])))
    for change in changes:
        if change.kind == "makeup":
            found.append(_entry(
                "makeup", change, f"{change.course.code} makeup class",
                at(change.day, change.start), at(change.day, change.end), day=change.day,
                detail=change.room, course=change.course, group="class",
                url=reverse("course", args=[change.course_id])))
    return found


def events_between(user, first, last):
    weekend = user.preferences.weekend
    begin, finish = day_bounds(first, last)
    rows = Event.objects.mine(user).filter(start__lt=finish).filter(
        Q(repeat="", end__gt=begin) | ~Q(repeat="") & (
            Q(repeat_until=None) | Q(repeat_until__gte=first - timedelta(days=1)))
    ).prefetch_related("changes")
    found = []
    for event in rows:
        extra = {"movable": True, "all_day": event.all_day, "group": event.kind,
                 "busy": not event.all_day, "detail": event.location, "repeat": event.repeat,
                 "url": reverse("edit", args=["events", event.pk])}
        if not event.repeat:
            found.append(_entry("event", event, event.title, event.start, event.end, **extra))
            continue
        start = timezone.localtime(event.start)
        length = event.end - event.start
        changes = {c.day: c for c in event.changes.all() if not c.deleted_at}
        for day in span(first - timedelta(days=1), last):
            change = changes.pop(day, None)
            if change is None:
                if repeats_on(event, day, start.date(), weekend):
                    moment = at(day, start.time())
                    if moment + length > begin:
                        found.append(_entry("event", event, event.title, moment,
                                            moment + length, **extra, ) | {"day": day})
            elif not change.cancelled and change.start < finish and change.end > begin:
                found.append(_entry("event", event, event.title, change.start, change.end,
                                    **extra) | {"day": day})
        for change in changes.values():  # moved into this range from outside it
            if not change.cancelled and change.start < finish and change.end > begin:
                found.append(_entry("event", event, event.title, change.start, change.end,
                                    **extra) | {"day": change.day})
    return found


def agenda(user, first, last, deadlines=True):
    """Everything on the calendar from the first day to the last, in order."""
    begin, finish = day_bounds(first, last)
    found = classes_between(user, first, last) + events_between(user, first, last)
    for task in Task.objects.mine(user).filter(scheduled_start__lt=finish,
                                               scheduled_end__gt=begin):
        found.append(_entry("task", task, task.title, task.scheduled_start, task.scheduled_end,
                            movable=True, done=task.closed, busy=not task.closed,
                            detail=task.get_priority_display(),
                            url=reverse("task", args=[task.pk])))
    for exam in Exam.objects.mine(user).filter(starts_at__gte=begin, starts_at__lt=finish) \
            .select_related("course"):
        found.append(_entry("exam", exam, f"{exam.course.code} {exam.title}", exam.starts_at,
                            exam.starts_at + timedelta(minutes=exam.minutes), detail=exam.room,
                            url=reverse("exam", args=[exam.pk])))
    if deadlines:
        for item in Assignment.objects.mine(user).filter(
                due_at__gte=begin, due_at__lt=finish).select_related("course"):
            found.append(_entry("assignment", item, f"{item.course.code} {item.title} due",
                                item.due_at, item.due_at + timedelta(minutes=15), busy=False,
                                done=item.done, url=reverse("edit", args=["assignments", item.pk])))
        for task in Task.objects.mine(user).filter(due_at__gte=begin, due_at__lt=finish,
                                                   scheduled_start=None):
            found.append(_entry("due", task, f"{task.title} due", task.due_at,
                                task.due_at + timedelta(minutes=15), busy=False,
                                done=task.closed, url=reverse("task", args=[task.pk])))
    return sorted(found, key=lambda e: (not e["all_day"], e["start"], e["end"]))


def conflicts(entries):
    """Pairs of busy entries that overlap."""
    busy = sorted((e for e in entries if e["busy"]), key=lambda e: e["start"])
    pairs = []
    for position, one in enumerate(busy):
        for other in busy[position + 1:]:
            if other["start"] >= one["end"]:
                break
            pairs.append((one, other))
    return pairs


def waking_hours(user, day):
    prefs = user.preferences
    start, end = at(day, prefs.wake_time), at(day, prefs.sleep_time)
    if end <= start:  # going to sleep after midnight
        end += timedelta(days=1)
    return start, end


def free_time(user, day, entries=None, after=None):
    """The gaps between busy entries while the student is awake."""
    start, end = waking_hours(user, day)
    if after:
        start = max(start, after)
    entries = agenda(user, day, day + timedelta(days=1), False) if entries is None else entries
    gaps, cursor = [], start
    for entry in sorted((e for e in entries if e["busy"]), key=lambda e: e["start"]):
        if entry["start"] > cursor:
            gaps.append((cursor, min(entry["start"], end)))
        cursor = max(cursor, entry["end"])
        if cursor >= end:
            break
    if cursor < end:
        gaps.append((cursor, end))
    return [(a, b) for a, b in gaps if b > a]


def round_up(moment, minutes=15):
    moment = moment.replace(second=0, microsecond=0) + (
        timedelta(minutes=1) if moment.second or moment.microsecond else timedelta())
    return moment + timedelta(minutes=-moment.minute % minutes)


def urgency(task, day):
    """Lower comes first: chosen for today, then deadline, then priority."""
    days = 60
    if task.due_at:
        days = (timezone.localtime(task.due_at).date() - day).days
    return (task.top_day != day, max(days, -1) + task.priority * 2, task.priority, task.pk)


def open_tasks(user):
    return Task.objects.mine(user).exclude(status__in=Task.CLOSED + [Task.Status.HOLD])


def suggest_day(user, day, work=50, rest=10, limit_hours=7):
    """Plan My Day. Fits unscheduled tasks into free time, most urgent first.

    Long tasks are split into blocks with a break after each, tasks waiting for another
    task are left out, and only about seven hours are filled so the plan stays realistic.
    Nothing is saved here.
    """
    now = timezone.now()
    if day < timezone.localdate():
        return {"blocks": [], "left_out": []}
    gaps = [[round_up(a), b] for a, b in free_time(
        user, day, after=now if day == timezone.localdate() else None)]
    candidates, waiting = [], []
    tasks = open_tasks(user).filter(Q(start_date=None) | Q(start_date__lte=day)).filter(
        Q(scheduled_start=None) | Q(scheduled_end__lt=now)).prefetch_related("depends_on")
    for task in tasks:
        blockers = [d.title for d in task.depends_on.all()
                    if not d.closed and not d.deleted_at and not d.archived]
        if blockers:
            waiting.append({"task": task, "why": f"waiting for {blockers[0]}"})
        else:
            candidates.append(task)
    candidates.sort(key=lambda t: urgency(t, day))
    budget, blocks, left_out = limit_hours * 60, [], []
    for task in candidates:
        need = max(10, task.estimate_minutes - task.actual_minutes)
        if need > budget:
            left_out.append({"task": task, "why": "the day is full enough"})
            continue
        trial, parts, left = [list(g) for g in gaps], [], need
        for gap in trial:
            while left > 0:
                room = int((gap[1] - gap[0]).total_seconds() // 60)
                size = min(left, work, room)
                if size < min(left, 25):
                    break
                end = gap[0] + timedelta(minutes=size)
                parts.append((gap[0], end))
                left -= size
                gap[0] = min(gap[1], round_up(end + timedelta(minutes=rest), 5))
            if left <= 0:
                break
        if left > 0:
            left_out.append({"task": task, "why": "no free time is long enough"})
            continue
        gaps, budget = trial, budget - need
        blocks += [{"task": task, "start": a, "end": b, "part": n + 1, "parts": len(parts)}
                   for n, (a, b) in enumerate(parts)]
    blocks.sort(key=lambda b: b["start"])
    return {"blocks": blocks, "left_out": left_out + waiting}


def suggest_move(user, entry, entries):
    """The next gap long enough for an entry that clashes."""
    length = entry["end"] - entry["start"]
    others = [e for e in entries if e is not entry]
    day = timezone.localtime(entry["start"]).date()
    for start, end in free_time(user, day, others, after=max(timezone.now(), entry["start"])):
        start = round_up(start)
        if start + length <= end:
            return start, start + length
    return None


@transaction.atomic
def finish_task(task):
    """Complete a task and, if it repeats, create the next one."""
    from apps.core.actions import record
    task.status, task.progress = Task.Status.DONE, 100
    task.completed_at = timezone.now()
    repeat, task.repeat = task.repeat, ""
    task.save()
    record(task, "Completed")
    if not repeat:
        return None
    weekend = task.user.preferences.weekend
    base = timezone.localtime(task.due_at) if task.due_at else timezone.localtime()
    day = next_date(base.date(), repeat, weekend)
    while day < timezone.localdate():
        day = next_date(day, repeat, weekend)
    due = at(day, base.time().replace(second=0, microsecond=0)) if task.due_at else None
    following = Task.objects.create(
        user=task.user, title=task.title, description=task.description, repeat=repeat,
        status=Task.Status.PLANNED, priority=task.priority, category=task.category,
        course=task.course, project=task.project, estimate_minutes=task.estimate_minutes,
        due_at=due, start_date=None if due else day,
        remind_at=due - (task.due_at - task.remind_at) if due and task.remind_at else None)
    following.tags.set(task.tags.all())
    Subtask.objects.bulk_create([Subtask(user=task.user, task=following, title=s.title)
                                 for s in task.subtasks.all() if not s.deleted_at])
    return following


def reopen_task(task):
    task.status, task.completed_at, task.progress = Task.Status.PLANNED, None, 0
    task.save(update_fields=["status", "completed_at", "progress", "updated_at"])


def unfinished_before(user, day):
    """Tasks that were planned for an earlier day and are still open."""
    return open_tasks(user).filter(scheduled_end__lt=day_bounds(day)[0])


def day_progress(user, day):
    """(done, total) for tasks that belong to this day."""
    begin, finish = day_bounds(day)
    rows = Task.objects.mine(user).exclude(status=Task.Status.CANCELLED).filter(
        Q(scheduled_start__gte=begin, scheduled_start__lt=finish) |
        Q(due_at__gte=begin, due_at__lt=finish) | Q(top_day=day) |
        Q(completed_at__gte=begin, completed_at__lt=finish))
    states = list(rows.distinct().values_list("status", flat=True))
    return states.count(Task.Status.DONE), len(states)
