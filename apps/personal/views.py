import calendar as month_calendar
import json
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.assistant.services import ai_ready, make_flashcards
from apps.core.actions import keep_version, versions
from apps.core.dates import heat_cells, parse_day, today
from apps.core.forms import form_for
from apps.core.registry import BY_KEY
from apps.core.templatetags.dayline import render_markdown
from apps.core.views import filtered, finished, journal_is_locked

from .models import MOODS, Goal, Habit, HabitLog, JournalEntry, Note
from .services import goal_progress, habit_stats


# ---------- habits ----------

@login_required
def habits(request):
    start = request.user.preferences.week_start
    rows = [habit_stats(h, today(), start) for h in
            Habit.objects.mine(request.user).prefetch_related("logs")]
    chosen = next((r for r in rows if str(r["habit"].pk) == request.GET.get("habit")), None)
    if chosen:
        kept = {d: 1 for d in chosen["met"]} if chosen["habit"].kind == "avoid" \
            or chosen["habit"].target == 1 else chosen["amounts"]
    else:
        kept = {}
        for row in rows:
            for day in row["met"]:
                kept[day] = kept.get(day, 0) + 1
    month = today().replace(day=1)
    report = []
    for row in rows:
        days = [d for d in row["met"] if month <= d <= today()]
        expected = today().day if row["habit"].frequency == "daily" else \
            max(1, round(today().day * row["habit"].times_per_week / 7))
        report.append({"habit": row["habit"], "days": len(days), "expected": expected,
                       "percent": min(100, len(days) * 100 / expected)})
    return render(request, "personal/habits.html", {
        "rows": rows, "chosen": chosen, "cells": heat_cells(kept, today(), week_start=start),
        "report": report, "month": month, "today": today(),
        "done": sum(r["done_today"] for r in rows)})


@login_required
@require_POST
def log_habit(request, pk):
    habit = get_object_or_404(Habit.objects.mine(request.user), pk=pk)
    day = parse_day(request.POST.get("day"), today())
    if day > today():
        return HttpResponseBadRequest("That day has not come yet.")
    old = habit.logs.filter(day=day).first()
    if "amount" in request.POST:
        try:
            amount = Decimal(request.POST["amount"])
            if not 0 <= amount < 100000:
                raise InvalidOperation
        except InvalidOperation:
            return HttpResponseBadRequest("That is not a number.")
    else:  # one tap switches the day on or off
        amount = None if old else (Decimal(0) if habit.kind == "avoid" else habit.target)
    if amount is None:
        old.delete()
    else:
        HabitLog.objects.update_or_create(user=request.user, habit=habit, day=day,
                                          defaults={"amount": amount})
    return finished(request, reverse("habits"))


# ---------- goals ----------

def goals_of(user):
    return Goal.objects.mine(user).prefetch_related("steps", "tasks", "habits__logs")


@login_required
def goals(request):
    rows, filters = filtered(request, BY_KEY["goals"], goals_of(request.user))
    groups = {}
    for goal in rows.distinct():
        goal.percent = goal_progress(goal, today(), request.user.preferences.week_start)
        groups.setdefault("Achieved" if goal.done else goal.get_horizon_display(), []).append(goal)
    order = [label for _, label in Goal._meta.get_field("horizon").choices] + ["Achieved"]
    return render(request, "personal/goals.html", {
        "filters": filters, "groups": [(name, groups[name]) for name in order if name in groups]})


@login_required
def goal(request, pk):
    item = get_object_or_404(goals_of(request.user) | Goal.objects.of(request.user), pk=pk)
    start = request.user.preferences.week_start
    return render(request, "personal/goal.html", {
        "goal": item, "percent": goal_progress(item, today(), start),
        "steps": item.steps.filter(deleted_at=None), "tasks": item.tasks.filter(deleted_at=None),
        "habits": [habit_stats(h, today(), start) for h in item.habits.filter(deleted_at=None)]})


# ---------- notes ----------

TOOLS = [("bold", "bold", "Bold"), ("italic", "italic", "Italic"), ("heading", "heading", "Heading"),
         ("list", "list", "List"), ("check", "square-check", "Checklist"),
         ("quote", "quote", "Quote"), ("code", "code", "Code"), ("math", "sigma", "Formula"),
         ("link", "link", "Link"), ("table", "table", "Table")]


def tree(rows):
    """Notes as (note, depth), pages directly below the page they are inside."""
    ids = {n.pk for n in rows}
    children = {}
    for note in rows:
        children.setdefault(note.parent_id if note.parent_id in ids else None, []).append(note)
    out, seen = [], set()

    def walk(parent, depth):
        for note in children.get(parent, []):
            if note.pk not in seen:
                seen.add(note.pk)
                out.append((note, min(depth, 5)))
                walk(note.pk, depth + 1)
    walk(None, 0)
    return out


@login_required
def notes(request):
    rows, filters = filtered(request, BY_KEY["notes"], Note.objects.mine(request.user))
    rows = list(rows.select_related("course").distinct())
    return render(request, "personal/notes.html", {
        "tree": tree(rows), "filters": filters, "recent": rows[:12]})


@login_required
@require_POST
def new_note(request):
    parent = request.POST.get("parent", "")
    note = Note.objects.create(
        user=request.user, title="Untitled", body=request.POST.get("body", "")[:20000],
        parent=get_object_or_404(Note.objects.mine(request.user), pk=parent) if parent else None)
    return redirect("note", note.pk)


@login_required
def note(request, pk):
    item = get_object_or_404(Note.objects.of(request.user).select_related("course", "parent"),
                             pk=pk)
    if request.method == "POST":
        chosen = get_object_or_404(versions(item), pk=request.POST.get("version") or 0)
        keep_version(item, item.title, item.body)
        item.title, item.body = chosen.title, chosen.body
        item.save()
        messages.success(request, "That version is back. The one it replaced is in the history.")
        return finished(request, reverse("note", args=[pk]))
    rows = list(Note.objects.mine(request.user).only("pk", "title", "parent_id", "pinned"))
    return render(request, "personal/note.html", {
        "note": item, "tree": tree(rows), "versions": versions(item)[:20],
        "ai": ai_ready(request.user) and request.user.preferences.ai_share_notes,
        "tools": TOOLS, "children": item.children.filter(deleted_at=None, archived=False),
        "stamp": item.updated_at.isoformat()})


@login_required
@require_POST
def save_note(request, pk):
    """Autosave. If the note changed somewhere else since it was opened, nothing is overwritten."""
    item = get_object_or_404(Note.objects.mine(request.user), pk=pk)
    try:
        data = json.loads(request.body)
        title, text = str(data["title"]).strip()[:200] or "Untitled", str(data["body"])
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest()
    if data.get("stamp") != item.updated_at.isoformat() and not data.get("force"):
        return JsonResponse({"conflict": True}, status=409)
    if (title, text) != (item.title, item.body):
        keep_version(item, item.title, item.body, gap_minutes=0 if data.get("force") else 5)
        item.title, item.body = title, text
        item.save()
    return JsonResponse({"stamp": item.updated_at.isoformat()})


@login_required
@require_POST
def preview(request):
    return HttpResponse(render_markdown(request.POST.get("body", "")[:200000]))


@login_required
@require_POST
def note_cards(request, pk):
    item = get_object_or_404(Note.objects.mine(request.user), pk=pk)
    deck, count = make_flashcards(request.user, item, use_ai=request.POST.get("ai") == "1")
    if not deck:
        messages.error(request, "No cards found. Write lines such as “Stack: last in, first out”, "
                                "or “Q:” and “A:” lines.")
        return finished(request, reverse("note", args=[pk]))
    messages.success(request, f"{count} new flashcards.")
    return redirect("deck", deck.pk)


# ---------- journal ----------

FIELDS = ["mood", "diary", "gratitude", "achievements", "challenges", "lessons", "intentions"]


@login_required
def journal(request):
    if journal_is_locked(request):
        return render(request, "personal/journal_lock.html")
    if request.user.preferences.journal_lock:  # stays open while it is being used
        request.session["journal_open_until"] = timezone.now().timestamp() + 1800
    day = min(parse_day(request.GET.get("day"), today()), today())
    entry = JournalEntry.objects.of(request.user).filter(day=day).first()
    if request.method == "POST":
        entry = entry or JournalEntry(user=request.user, day=day)
        form = form_for(BY_KEY["journal"])({**request.POST.dict(), "day": day.isoformat()},
                                           instance=entry, user=request.user)
        if form.is_valid():
            entry.deleted_at, entry.archived = None, False
            form.save()
            messages.success(request, "Journal saved.")
            return redirect(f"{reverse('journal')}?day={day}")
    else:
        form = form_for(BY_KEY["journal"])(
            instance=entry if entry and not entry.deleted_at else None, user=request.user)
    month = parse_day(f"{request.GET.get('month', '')}-01", day.replace(day=1))
    written = {e.day: e for e in JournalEntry.objects.mine(request.user).filter(
        day__year=month.year, day__month=month.month)}
    weeks = month_calendar.Calendar(request.user.preferences.week_start).monthdatescalendar(
        month.year, month.month)
    return render(request, "personal/journal.html", {
        "form": form, "fields": [form[n] for n in FIELDS[1:]], "mood": form["mood"], "day": day,
        "entry": entry, "moods": MOODS, "month": month, "today": today(),
        "previous": month - timedelta(days=1), "following": month + timedelta(days=32),
        "weeks": [[{"day": d, "entry": written.get(d), "here": d.month == month.month}
                   for d in w] for w in weeks],
        "locked": bool(request.user.preferences.journal_lock)})


@login_required
@require_POST
def journal_door(request):
    """Open or close the journal. Five wrong tries block it for ten minutes."""
    if request.POST.get("close"):
        request.session.pop("journal_open_until", None)
        return redirect("journal")
    key = f"journal-tries-{request.user.pk}"
    if cache.get(key, 0) >= 5:
        messages.error(request, "Too many wrong tries. Wait ten minutes.")
    elif check_password(request.POST.get("code", ""), request.user.preferences.journal_lock):
        cache.delete(key)
        request.session["journal_open_until"] = timezone.now().timestamp() + 1800
    else:
        cache.add(key, 0, 600)
        cache.incr(key)
        messages.error(request, "That is not the right journal password.")
    return redirect("journal")


