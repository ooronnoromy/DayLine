from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.db.models.functions import Coalesce
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.dates import parse_day, span, today
from apps.core.forms import form_for
from apps.core.registry import BY_KEY
from apps.core.views import finished

from .models import WellnessGoal, WellnessLog

MEASURES = [("sleep_hours", "Sleep", "hours"), ("water_glasses", "Water", "glasses"),
            ("exercise_minutes", "Exercise", "minutes"), ("steps", "Steps", "steps"),
            ("screen_minutes", "Screen time", "minutes"), ("mood", "Mood", "of 5")]


@login_required
def wellness(request):
    user = request.user
    day = min(parse_day(request.GET.get("day"), today()), today())
    log = WellnessLog.objects.mine(user).filter(day=day).first()
    form = form_for(BY_KEY["wellness"])(
        {**request.POST.dict(), "day": day.isoformat()} if request.method == "POST" else None,
        instance=log or WellnessLog(user=user, day=day), user=user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect(f"{reverse('wellness')}?day={day}")
    days = span(today() - timedelta(days=6), today())
    logs = {x.day: x for x in WellnessLog.objects.mine(user).filter(day__in=days)}
    goals = {g.measure: g for g in WellnessGoal.objects.mine(user)}
    overview = []
    for name, label, unit in MEASURES:
        values = [getattr(logs[d], name) if d in logs else None for d in days]
        known = [float(v) for v in values if v is not None]
        goal = goals.get(name)
        met = goal and sum(v <= goal.amount if name == "screen_minutes" else v >= goal.amount
                           for v in values if v is not None)
        overview.append({
            "name": name, "label": label, "unit": unit, "goal": goal, "met": met,
            "days": len(known), "average": round(sum(known) / len(known), 1) if known else None,
            "chart": {"labels": [d.strftime("%a") for d in days], "name": label, "unit": unit,
                      "values": [None if v is None else float(v) for v in values],
                      "goal": float(goal.amount) if goal else None}})
    return render(request, "wellness/wellness.html", {
        "form": form, "fields": [f for f in form if f.name != "day"], "day": day, "log": log,
        "overview": overview, "previous": day - timedelta(days=1),
        "following": day + timedelta(days=1), "is_today": day == today(),
        "goals": goals.values()})


@login_required
@require_POST
def drink(request):
    log, _ = WellnessLog.objects.get_or_create(user=request.user, day=today(), deleted_at=None)
    WellnessLog.objects.filter(pk=log.pk).update(
        water_glasses=Coalesce(F("water_glasses"), 0) + 1)
    return finished(request, reverse("wellness"))
