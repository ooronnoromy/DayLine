import json
import uuid
from datetime import UTC, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import Preferences
from apps.assistant.services import read_task
from apps.core.actions import history, record
from apps.core.dates import at, day_bounds, parse_day, parse_moment, today
from apps.core.forms import form_for
from apps.core.models import Tag
from apps.core.registry import BY_KEY
from apps.core.views import back, filtered, finished

from .models import DayReview, DayTemplate, Event, EventChange, Priority, Subtask, Task
from .services import (agenda, conflicts, day_progress, finish_task, open_tasks, reopen_task,
                       suggest_move, unfinished_before, urgency)


def body(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def wall_clock(moment):
    """The time on the student's clock. The calendar shows it as it is, on any device."""
    return timezone.localtime(moment).strftime("%Y-%m-%dT%H:%M:%S")


# ---------- calendar data ----------

@login_required
@require_GET
def feed(request):
    """Everything FullCalendar shows, from one place for every calendar in Dayline."""
    start, end = (parse_moment(request.GET.get(k, "").rstrip("Z")) for k in ("start", "end"))
    if not (start and end and timedelta(0) < end - start <= timedelta(days=62)):
        return HttpResponseBadRequest("Ask for at most two months.")
    first = timezone.localtime(start).date()
    last = timezone.localtime(end - timedelta(seconds=1)).date()
    only = request.GET.get("only")
    rows = agenda(request.user, first, last)
    if only == "tasks":
        rows = [r for r in rows if r["type"] in ("task", "due")]
    return JsonResponse([{
        "id": f"{r['type']}-{r['id']}-{r['day'] or ''}", "title": r["title"],
        "start": wall_clock(r["start"]),
        "end": wall_clock(r["end"]), "allDay": r["all_day"],
        "editable": r["movable"], "url": r["url"],
        "classNames": [f"ev-{r['group']}"] + ["ev-done"] * r["done"],
        "extendedProps": {"type": r["type"], "pk": r["id"], "detail": r["detail"],
                          "day": r["day"] and r["day"].isoformat()}} for r in rows], safe=False)


@login_required
@require_POST
def move(request):
    """Drag, drop and resize. One date of a repeating event changes only that date."""
    data = body(request)
    start, end = parse_moment(data.get("start")), parse_moment(data.get("end"))
    if not start:
        return HttpResponseBadRequest("When?")
    if data.get("type") in ("task", "due"):
        task = get_object_or_404(Task.objects.mine(request.user), pk=data.get("id"))
        end = end or start + timedelta(minutes=max(15, task.estimate_minutes))
        if end <= start:
            return HttpResponseBadRequest("The end must be after the start.")
        task.scheduled_start, task.scheduled_end = start, end
        if task.status == Task.Status.INBOX:
            task.status = Task.Status.PLANNED
        task.save()
        record(task, f"Planned for {timezone.localtime(start):%a %d %b, %H:%M}")
    elif data.get("type") == "event":
        event = get_object_or_404(Event.objects.mine(request.user), pk=data.get("id"))
        end = end or start + (event.end - event.start)
        if end <= start:
            return HttpResponseBadRequest("The end must be after the start.")
        day = parse_day(data.get("day"))
        if event.repeat and day:
            EventChange.objects.update_or_create(
                user=request.user, event=event, day=day,
                defaults={"start": start, "end": end, "cancelled": False, "deleted_at": None})
        else:
            event.start, event.end = start, end
            event.all_day = bool(data.get("allDay"))
            event.save()
    else:
        return HttpResponseBadRequest("This cannot be moved.")
    return JsonResponse({"ok": True})


@login_required
@require_POST
def skip(request, pk):
    """Cancel one date of a repeating event."""
    event = get_object_or_404(Event.objects.mine(request.user), pk=pk)
    day = parse_day(request.POST.get("day"))
    if not day or not event.repeat:
        return HttpResponseBadRequest()
    EventChange.objects.update_or_create(user=request.user, event=event, day=day,
                                         defaults={"cancelled": True, "deleted_at": None})
    messages.success(request, f"{event.title} is skipped on {day:%A %d %B}.")
    return finished(request, reverse("my_day"))


# ---------- my day, week, calendar ----------

VIEWS = {"timeline": "Timeline", "list": "List", "month": "Calendar", "agenda": "Agenda"}


@login_required
def my_day(request):
    user = request.user
    day = parse_day(request.GET.get("day"), today())
    view = request.GET.get("view") if request.GET.get("view") in VIEWS else "timeline"
    entries = agenda(user, day, day)
    noon, evening = at(day, time(12)), at(day, time(17))
    clashes = []
    for one, other in conflicts(entries):
        loose = next((e for e in (other, one) if e["type"] == "task"), None)
        clashes.append({"one": one, "other": other, "task": loose,
                        "free": loose and suggest_move(user, loose, entries)})
    top = list(Task.objects.mine(user).filter(top_day=day))
    done, total = day_progress(user, day)
    waiting = sorted(open_tasks(user).filter(scheduled_start=None), key=lambda t: urgency(t, day))
    first = day - timedelta(days=(day.weekday() - user.preferences.week_start) % 7)
    review = DayReview.objects.mine(user).filter(day=day).first()
    return render(request, "planner/my_day.html", {
        "day": day, "is_today": day == today(), "view": view, "views": VIEWS,
        "parts": [("Morning", [e for e in entries if e["start"] < noon]),
                  ("Afternoon", [e for e in entries if noon <= e["start"] < evening]),
                  ("Evening", [e for e in entries if e["start"] >= evening])],
        "entries": entries, "clashes": clashes, "top": top, "done": done, "total": total,
        "percent": round(done * 100 / total) if total else 0, "waiting": waiting[:30],
        "choices": [t for t in waiting if t not in top][:50],
        "before": unfinished_before(user, today()) if day == today() else [],
        "week": [first + timedelta(days=n) for n in range(7)],
        "previous": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "templates": DayTemplate.objects.mine(user),
        "review": form_for(BY_KEY["reviews"])(instance=review, user=user)})


@login_required
@require_POST
def save_review(request, day):
    day = parse_day(day)
    if not day:
        raise Http404
    review = DayReview.objects.of(request.user).filter(day=day).first() \
        or DayReview(user=request.user, day=day)
    review.deleted_at, review.archived = None, False
    form = form_for(BY_KEY["reviews"])({**request.POST.dict(), "day": day.isoformat()},
                                       instance=review, user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Day review saved.")
    else:
        messages.error(request, "The review could not be saved.")
    return finished(request, f"{reverse('my_day')}?day={day}")


@login_required
@require_POST
def top_priority(request, day):
    day = parse_day(day)
    task = get_object_or_404(Task.objects.mine(request.user), pk=request.POST.get("task") or 0)
    if not day:
        raise Http404
    if task.top_day == day:
        task.top_day = None
    elif Task.objects.mine(request.user).filter(top_day=day).count() >= 3:
        messages.error(request, "Three priorities are enough. Remove one first.")
        return finished(request, reverse("my_day"))
    else:
        task.top_day = day
    task.save(update_fields=["top_day", "updated_at"])
    return finished(request, reverse("my_day"))


@login_required
@require_POST
@transaction.atomic
def carry(request):
    """Move unfinished tasks to another day, at the same time of day."""
    day = parse_day(request.POST.get("day"), today())
    tasks = unfinished_before(request.user, today())
    if request.POST.get("task"):
        tasks = Task.objects.mine(request.user).filter(pk=request.POST["task"])
    count = 0
    for task in tasks:
        length = (task.scheduled_end or timezone.now()) - (task.scheduled_start or timezone.now())
        if task.scheduled_start:
            task.scheduled_start = at(day, timezone.localtime(task.scheduled_start).time())
            task.scheduled_end = task.scheduled_start + length
        else:
            task.start_date = day
        task.save()
        record(task, f"Moved to {day:%a %d %b}")
        count += 1
    messages.success(request, f"{count} task{'s' * (count != 1)} moved to {day:%A %d %B}.")
    return finished(request, reverse("my_day"))


@login_required
@require_POST
@transaction.atomic
def template(request, day):
    """Save this day as a template, or fill the day from one."""
    day = parse_day(day)
    if not day:
        raise Http404
    if request.POST.get("template"):
        chosen = get_object_or_404(DayTemplate.objects.mine(request.user),
                                   pk=request.POST["template"])
        for block in chosen.blocks:
            start, end = (at(day, time.fromisoformat(block[k])) for k in ("start", "end"))
            Event.objects.create(
                user=request.user, title=block["title"], kind=block["kind"], start=start,
                end=end if end > start else end + timedelta(days=1))
        messages.success(request, f"{chosen.name} added to {day:%A}.")
    else:
        blocks = [{"title": e["title"], "kind": e["group"] if e["type"] == "event" else "activity",
                   "start": timezone.localtime(e["start"]).strftime("%H:%M"),
                   "end": timezone.localtime(e["end"]).strftime("%H:%M")}
                  for e in agenda(request.user, day, day, False)
                  if e["type"] in ("event", "task") and not e["all_day"]]
        name = request.POST.get("name", "").strip()[:80]
        if not blocks or not name:
            messages.error(request, "Give it a name, and plan something on this day first.")
        else:
            DayTemplate.objects.create(user=request.user, name=name, blocks=blocks)
            messages.success(request, f"Saved as {name}.")
    return finished(request, f"{reverse('my_day')}?day={day}")


@login_required
def week(request):
    waiting = sorted(open_tasks(request.user).filter(scheduled_start=None),
                     key=lambda t: urgency(t, today()))
    return render(request, "planner/week.html", {"waiting": waiting[:40]})


@login_required
def calendar(request):
    return render(request, "planner/calendar.html")


def ics_escape(text):
    return str(text).replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,") \
        .replace("\r", "").replace("\n", r"\n")


def ics_line(text):
    """The format allows 75 bytes a line, so longer ones continue on the next."""
    out, size = "", 0
    for letter in text:
        width = len(letter.encode())
        if size + width > 73:
            out, size = out + "\r\n ", 1
        out, size = out + letter, size + width
    return out


def calendar_feed(_request, key):
    """A private address that Google Calendar or a phone calendar can subscribe to."""
    prefs = get_object_or_404(Preferences.objects.select_related("user"), calendar_key=key or "-")
    with timezone.override(ZoneInfo(prefs.timezone)):
        rows = agenda(prefs.user, today() - timedelta(days=30), today() + timedelta(days=120))
        stamp = "%Y%m%dT%H%M%SZ"
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dayline//EN", "X-WR-CALNAME:Dayline"]
        for r in rows:
            start, end = r["start"].astimezone(UTC), r["end"].astimezone(UTC)
            lines += ["BEGIN:VEVENT",
                      f"UID:{r['type']}-{r['id']}-{r['day'] or ''}@dayline",
                      f"DTSTAMP:{start.strftime(stamp)}", f"DTSTART:{start.strftime(stamp)}",
                      f"DTEND:{end.strftime(stamp)}", f"SUMMARY:{ics_escape(r['title'])}",
                      f"LOCATION:{ics_escape(r['detail'] or '')}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return HttpResponse("\r\n".join(map(ics_line, lines)) + "\r\n",
                        content_type="text/calendar; charset=utf-8")


# ---------- tasks ----------

TASK_VIEWS = [("list", "List"), ("board", "Board"), ("matrix", "Matrix"), ("today", "Today"),
              ("upcoming", "Upcoming"), ("overdue", "Overdue"), ("calendar", "Calendar")]
SORTS = {"smart": "Deadline and priority", "due": "Deadline", "priority": "Priority",
         "new": "Newest", "title": "Name", "mine": "My own order"}


@login_required
def tasks(request):
    user, now = request.user, timezone.now()
    view = request.GET.get("view") if request.GET.get("view") in dict(TASK_VIEWS) else "list"
    module = BY_KEY["tasks"]
    rows, filters = filtered(request, module, Task.objects.mine(user))
    rows = rows.select_related("course", "project", "category").annotate(
        steps=Count("subtasks", Q(subtasks__deleted_at=None), distinct=True),
        steps_done=Count("subtasks", Q(subtasks__deleted_at=None, subtasks__done=True),
                         distinct=True)).prefetch_related("tags").distinct()
    begin, finish = day_bounds(today())
    showing_status = bool(request.GET.get("status"))
    if view != "board" and not showing_status:
        rows = rows.exclude(status__in=Task.CLOSED)
    if view == "today":
        rows = rows.filter(Q(due_at__lt=finish) | Q(top_day=today()) |
                           Q(scheduled_start__gte=begin, scheduled_start__lt=finish))
    elif view == "upcoming":
        rows = rows.filter(due_at__gte=now)
    elif view == "overdue":
        rows = rows.filter(due_at__lt=now)
    elif view == "board":
        rows = rows.exclude(status__in=Task.CLOSED, updated_at__lt=now - timedelta(days=14))
    sort = request.GET.get("sort") if request.GET.get("sort") in SORTS else "smart"
    rows = list(rows[:500])
    if view != "board":
        key = {"smart": lambda t: urgency(t, today()), "priority": lambda t: t.priority,
               "due": lambda t: (t.due_at is None, t.due_at or now), "new": lambda t: -t.pk,
               "title": lambda t: t.title.lower(), "mine": lambda t: t.position}[sort]
        rows.sort(key=key)
    soon = now + timedelta(days=2)
    quadrants = []
    if view == "matrix":
        def urgent(t):
            return t.priority == Priority.URGENT or bool(t.due_at and t.due_at <= soon)
        for title, hint, important, is_urgent in (
                ("Do first", "Important and urgent", True, True),
                ("Schedule", "Important, not urgent", True, False),
                ("Do quickly", "Urgent, less important", False, True),
                ("Leave for later", "Neither", False, False)):
            quadrants.append((title, hint, [t for t in rows if (t.priority <= 2) == important
                                            and urgent(t) == is_urgent]))
    return render(request, "planner/tasks.html", {
        "module": module, "view": view, "views": TASK_VIEWS, "rows": rows, "filters": filters,
        "columns": [(value, label, [t for t in rows if t.status == value][:15 if value in Task.CLOSED else None])
                    for value, label in Task.Status.choices] if view == "board" else [],
        "quadrants": quadrants, "sort": sort, "sorts": SORTS, "now": now,
        "statuses": Task.Status.choices, "priorities": Priority.choices,
        "all_tags": Tag.objects.mine(user)})


@login_required
def task(request, pk):
    item = get_object_or_404(Task.objects.of(request.user).select_related(
        "course", "project", "category"), pk=pk)
    return render(request, "planner/task.html", {
        "task": item, "subtasks": item.subtasks.filter(deleted_at=None),
        "needs": item.depends_on.filter(deleted_at=None),
        "blocks": item.blocks.filter(deleted_at=None), "history": history(item),
        "sessions": item.sessions.exclude(finished_at=None)[:20]})


@login_required
@require_POST
def quick_add(request):
    """One line becomes a task. Also takes tasks that were written while offline."""
    offline = request.content_type == "application/json"
    items = body(request).get("items", []) if offline else [
        {"text": request.POST.get("text", ""), "client_id": str(uuid.uuid4())}]
    accepted = []
    for item in items[:100] if isinstance(items, list) else []:
        text = str(item.get("text", "")).strip()[:400] if isinstance(item, dict) else ""
        try:
            client_id = uuid.UUID(str(item.get("client_id"))) if text else None
        except ValueError:
            continue
        if not text:
            continue
        fields = read_task(request.user, text)
        # Sending the same offline task twice must not make two tasks.
        new, made = Task.objects.get_or_create(
            user=request.user, client_id=client_id, defaults={
                "title": fields["title"], "priority": fields["priority"],
                "estimate_minutes": fields["minutes"], "due_at": parse_moment(fields["due"]),
                "course_id": fields["course"], "status": Task.Status.PLANNED if fields["due"]
                else Task.Status.INBOX})
        if made:
            record(new, "Created")
        accepted.append(str(client_id))
    if offline:
        return JsonResponse({"accepted": accepted})
    messages.success(request, "Task added.") if accepted else \
        messages.error(request, "Write what you need to do.")
    return finished(request, reverse("tasks"))


@login_required
@require_POST
def complete(request, pk):
    item = get_object_or_404(Task.objects.mine(request.user), pk=pk)
    if item.closed:
        reopen_task(item)
        messages.success(request, "Task opened again.")
    else:
        following = finish_task(item)
        messages.success(request, "Done." if not following else
                         "Done. The next one is ready" + (
                             f" for {timezone.localtime(following.due_at):%a %d %b}."
                             if following.due_at else "."))
    return finished(request, reverse("tasks"))


@login_required
@require_POST
def add_subtask(request, pk):
    item = get_object_or_404(Task.objects.mine(request.user), pk=pk)
    title = request.POST.get("title", "").strip()[:200]
    if title:
        Subtask.objects.create(user=request.user, task=item, title=title)
    return finished(request, reverse("task", args=[pk]))


@login_required
@require_POST
@transaction.atomic
def reorder(request):
    """A card was dropped on the board, or a row moved in the list."""
    data = body(request)
    ids = [i for i in data.get("order", []) if isinstance(i, int)][:500]
    mine = {t.pk: t for t in Task.objects.mine(request.user).filter(pk__in=ids)}
    for position, pk in enumerate(ids):
        if pk in mine:
            Task.objects.filter(pk=pk).update(position=position)
    status, moved = data.get("status"), mine.get(data.get("moved"))
    if status in Task.Status.values and moved and moved.status != status:
        moved.refresh_from_db()
        if status == Task.Status.DONE:
            finish_task(moved)
        else:
            moved.status, moved.completed_at = status, None
            moved.save()
            record(moved, f"Moved to {moved.get_status_display()}")
    return JsonResponse({"ok": True})


@login_required
@require_POST
@transaction.atomic
def bulk(request):
    rows = Task.objects.mine(request.user).filter(
        pk__in=[i for i in request.POST.getlist("ids") if i.isdigit()])
    what, value = (request.POST.get("change", "") + ":").split(":")[:2]
    count = 0
    for item in rows:
        if what == "status" and value in Task.Status.values:
            if value == Task.Status.DONE:
                if not item.closed:
                    finish_task(item)
            else:
                item.status, item.completed_at = value, None
                item.save()
        elif what == "priority" and value in ("1", "2", "3", "4"):
            item.priority = int(value)
            item.save()
        elif what == "tag":
            item.tags.add(get_object_or_404(Tag.objects.mine(request.user), pk=value or 0))
        elif what == "archive":
            item.archived = True
            item.save()
        elif what == "delete":
            item.soft_delete()
        else:
            break
        record(item, f"Changed {what} with others")
        count += 1
    messages.success(request, f"{count} task{'s' * (count != 1)} changed."
                     + (" You can get them back in Archive." if what == "delete" else ""))
    return redirect(back(request, reverse("tasks")))
