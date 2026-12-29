from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.academics.models import Course
from apps.core.dates import day_bounds, streak, today, week_of
from apps.core.registry import BY_KEY
from apps.core.views import filtered, finished, is_hx
from apps.developer.models import Project
from apps.planner.services import open_tasks

from .models import CardReview, Deck, Flashcard, FocusSession
from .services import QUALITY, elapsed, finish, minutes_by_day, review, running, study_minutes

LENGTHS = {"focus": 25, "short": 5, "long": 15}


@login_required
def focus(request):
    user, prefs = request.user, request.user.preferences
    session = running(user)
    begin, end = day_bounds(today())
    recent = FocusSession.objects.mine(user).exclude(finished_at=None)
    rounds = recent.filter(kind="focus", started_at__gte=begin, started_at__lt=end).count()
    first, last = week_of(today(), prefs.week_start)
    daily, weekly = study_minutes(user, today(), today()), study_minutes(user, first, last)
    latest = recent.first()
    after_focus = latest and latest.kind == "focus" and \
        (timezone.now() - latest.finished_at).total_seconds() < 600
    return render(request, "study/focus.html", {
        "kinds": FocusSession.Kind.choices, "session": session, "state": session and {
            "elapsed": elapsed(session), "planned": session.planned_seconds,
            "paused": bool(session.paused_at)},
        "rounds": rounds, "in_set": rounds % 4 or (4 if rounds and after_focus else 0),
        "suggest": ("long" if rounds % 4 == 0 else "short") if after_focus and rounds else "focus",
        "courses": Course.objects.mine(user), "tasks": open_tasks(user)[:100],
        "projects": Project.objects.mine(user).filter(status="active"),
        "chosen_task": request.GET.get("task", ""), "chosen_course": request.GET.get("course", ""),
        "chosen_project": request.GET.get("project", ""),
        "daily": daily, "weekly": weekly,
        "daily_percent": daily * 100 / (prefs.daily_study_minutes or 1),
        "weekly_percent": weekly * 100 / (prefs.weekly_study_minutes or 1),
        "streak": streak(minutes_by_day(user, date(2000, 1, 1), today()), today()),
        "recent": recent.select_related("course", "task")[:8]})


@login_required
@require_POST
def start(request):
    user, kind = request.user, request.POST.get("kind", "focus")
    if kind not in FocusSession.Kind.values:
        return HttpResponseBadRequest()
    try:
        minutes = int(request.POST.get("minutes") or LENGTHS.get(kind, 0))
    except ValueError:
        minutes = LENGTHS.get(kind, 0)
    minutes = 0 if kind == "stopwatch" else max(1, min(240, minutes))

    def chosen(rows, name):
        value = request.POST.get(name, "")
        return get_object_or_404(rows, pk=value) if value.isdigit() else None
    links = {} if kind in ("short", "long") else {
        "course": chosen(Course.objects.mine(user), "course"),
        "task": chosen(open_tasks(user), "task"),
        "project": chosen(Project.objects.mine(user), "project")}
    if links.get("task") and not links["course"]:
        links["course"] = links["task"].course
    current = running(user)
    if current:
        finish(current)
    try:
        with transaction.atomic():
            FocusSession.objects.create(user=user, kind=kind, planned_seconds=minutes * 60, **links)
    except IntegrityError:
        messages.error(request, "Another timer has just started.")
    return finished(request, reverse("focus"))


@login_required
@require_POST
def control(request, action):
    session = running(request.user)
    if session and action == "pause" and not session.paused_at:
        session.paused_at = timezone.now()
        session.save()
    elif session and action == "resume" and session.paused_at:
        session.paused_seconds += int((timezone.now() - session.paused_at).total_seconds())
        session.paused_at = None
        session.save()
    elif session and action == "finish":
        saved = finish(session)
        messages.success(request, f"{saved.seconds // 60} minutes saved." if saved
                         else "Shorter than a minute, so it was not saved.")
    elif action not in ("pause", "resume", "finish"):
        raise Http404
    return finished(request, reverse("focus"))


@login_required
def state(request):
    """The timer on the server, so every tab and device shows the same time."""
    session = running(request.user)
    return JsonResponse({"running": bool(session)} if not session else {
        "running": True, "elapsed": elapsed(session), "planned": session.planned_seconds,
        "paused": bool(session.paused_at)})


# ---------- flashcards ----------

def due_cards(user, deck=None):
    rows = Flashcard.objects.mine(user).filter(due__lte=today(), deck__deleted_at=None,
                                               deck__archived=False)
    return rows.filter(deck=deck) if deck else rows


@login_required
def decks(request):
    rows, filters = filtered(request, BY_KEY["decks"], Deck.objects.mine(request.user))
    rows = list(rows.select_related("course").prefetch_related("cards"))
    for deck in rows:
        cards = [c for c in deck.cards.all() if not c.deleted_at and not c.archived]
        deck.total, deck.due = len(cards), sum(c.due <= today() for c in cards)
        deck.known = sum(c.interval >= 21 for c in cards)
    return render(request, "study/decks.html", {
        "rows": rows, "filters": filters, "due": due_cards(request.user).count()})


@login_required
def deck(request, pk):
    item = get_object_or_404(Deck.objects.of(request.user), pk=pk)
    return render(request, "study/deck.html", {
        "deck": item, "cards": item.cards.filter(deleted_at=None, archived=False),
        "due": due_cards(request.user, item).count(), "today": today(),
        "history": CardReview.objects.mine(request.user).filter(
            card__deck=item).select_related("card")[:15],
        "answers": {value: name.capitalize() for name, value in QUALITY.items()}})


@login_required
def review_cards(request, pk=None):
    item = get_object_or_404(Deck.objects.mine(request.user), pk=pk) if pk else None
    if request.method == "POST":
        card = get_object_or_404(due_cards(request.user, item), pk=request.POST.get("card") or 0)
        if request.POST.get("answer") not in QUALITY:
            return HttpResponseBadRequest()
        review(card, request.POST["answer"])
        if not is_hx(request):
            return redirect(request.path)
    cards = due_cards(request.user, item).select_related("deck")
    return render(request, "study/review_card.html" if is_hx(request) else "study/review.html",
                  {"deck": item, "card": cards.first(), "left": cards.count()})
