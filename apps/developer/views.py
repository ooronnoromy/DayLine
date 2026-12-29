from collections import Counter, defaultdict
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.actions import keep_version, versions
from apps.core.dates import heat_cells, longest_streak, streak, today
from apps.core.registry import BY_KEY
from apps.core.views import describe, filtered, finished
from apps.planner.views import body
from apps.study.models import FocusSession

from .models import CodingProblem, Issue, Project, Roadmap, RoadmapStep, Snippet
from .services import ImportProblem, import_codeforces
from .starters import STARTERS


@login_required
def coding(request):
    everything = list(CodingProblem.objects.mine(request.user))
    solved = Counter(p.day for p in everything if p.solved)
    topics = defaultdict(lambda: [0, 0])
    for p in everything:
        topics[p.topic or "No topic"][0] += p.solved
        topics[p.topic or "No topic"][1] += 1
    module = BY_KEY["problems"]
    rows, filters = filtered(request, module, CodingProblem.objects.mine(request.user))
    return render(request, "developer/coding.html", {
        "total": len(everything), "solved": sum(p.solved for p in everything),
        "streak": streak(solved, today()), "best": longest_streak(solved),
        "today_count": solved.get(today(), 0),
        "cells": heat_cells(solved, today(), week_start=request.user.preferences.week_start),
        "topics": [{"name": n, "solved": s, "tried": t, "percent": s * 100 / t} for n, (s, t)
                   in sorted(topics.items(), key=lambda x: -x[1][1])[:12]],
        "review": [p for p in everything if p.review_on and p.review_on <= today()],
        "unsolved": [p for p in everything if not p.solved][:10],
        "levels": Counter(p.get_difficulty_display() for p in everything if p.solved),
        "module": module, "rows": describe(module, rows[:100]), "filters": filters})


@login_required
@require_POST
def coding_import(request):
    try:
        count = import_codeforces(request.user, request.POST.get("handle", "").strip())
    except ImportProblem as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{count} new problems from Codeforces." if count
                         else "Everything from Codeforces is already here.")
    return finished(request, reverse("coding"))


@login_required
@require_POST
def reviewed(request, pk):
    """Revised once more: come back after about twice as long."""

    problem = get_object_or_404(CodingProblem.objects.mine(request.user), pk=pk)
    gap = max(3, min(90, 2 * (today() - max(problem.day, problem.updated_at.date())).days))
    problem.review_on, problem.solved = today() + timedelta(days=gap), True
    problem.save()
    messages.success(request, f"Next revision on {problem.review_on:%A %d %B}.")
    return finished(request, reverse("coding"))


@login_required
def project(request, pk):
    item = get_object_or_404(Project.objects.of(request.user), pk=pk)
    issues = list(item.issues.filter(deleted_at=None, archived=False))
    milestones = list(item.milestones.filter(deleted_at=None, archived=False))
    tasks = item.task_set.filter(deleted_at=None, archived=False)
    done = sum(i.status == "done" for i in issues) + sum(m.done for m in milestones)
    total = len(issues) + len(milestones)
    seconds = sum(FocusSession.objects.mine(request.user).filter(project=item).values_list(
        "seconds", flat=True)) + 60 * sum(tasks.values_list("actual_minutes", flat=True))
    return render(request, "developer/project.html", {
        "project": item, "milestones": milestones, "tasks": tasks[:20], "done": done,
        "total": total, "percent": done * 100 / total if total else 0, "minutes": seconds // 60,
        "columns": [(v, t, [i for i in issues if i.status == v]) for v, t in Issue.STATUSES]})


@login_required
@require_POST
def move_issue(request):
    data = body(request)
    issue = get_object_or_404(Issue.objects.mine(request.user), pk=data.get("moved") or 0)
    if data.get("status") not in dict(Issue.STATUSES):
        return HttpResponseBadRequest()
    issue.status = data["status"]
    issue.save()
    return JsonResponse({"ok": True})


@login_required
def roadmaps(request):
    rows = list(Roadmap.objects.mine(request.user).prefetch_related("steps"))
    for item in rows:
        steps = [s for s in item.steps.all() if not s.deleted_at]
        item.total, item.finished = len(steps), sum(s.done for s in steps)
        item.percent = item.finished * 100 / len(steps) if steps else 0
        item.next = next((s for s in steps if not s.done), None)
    have = {r.name for r in rows}
    return render(request, "developer/roadmaps.html", {
        "rows": rows, "starters": [name for name in STARTERS if name not in have]})


@login_required
@require_POST
@transaction.atomic
def start_roadmap(request):
    name = request.POST.get("name")
    if name not in STARTERS:
        return HttpResponseBadRequest()
    resource, modules = STARTERS[name]
    item = Roadmap.objects.create(user=request.user, name=name,
                                  description=f"Main resource: {resource}")
    RoadmapStep.objects.bulk_create([
        RoadmapStep(user=request.user, roadmap=item, module=module, title=title,
                    resource=resource)
        for module, titles in modules.items() for title in titles])
    return redirect("roadmap", item.pk)


@login_required
def roadmap(request, pk):
    item = get_object_or_404(Roadmap.objects.of(request.user), pk=pk)
    modules = {}
    for step in item.steps.filter(deleted_at=None):
        modules.setdefault(step.module, []).append(step)
    steps = [s for group in modules.values() for s in group]
    done = sum(s.done for s in steps)
    return render(request, "developer/roadmap.html", {
        "roadmap": item, "done": done, "total": len(steps),
        "modules": [(name, group, sum(s.done for s in group)) for name, group in modules.items()],
        "percent": done * 100 / len(steps) if steps else 0})


@login_required
def snippets(request):
    module = BY_KEY["snippets"]
    rows, filters = filtered(request, module, Snippet.objects.mine(request.user))
    return render(request, "developer/snippets.html", {
        "rows": rows.prefetch_related("tags").distinct()[:60], "filters": filters})


@login_required
def snippet(request, pk):
    item = get_object_or_404(Snippet.objects.of(request.user).prefetch_related("tags"), pk=pk)
    old = versions(item)
    if request.method == "POST":
        chosen = get_object_or_404(old, pk=request.POST.get("version") or 0)
        keep_version(item, item.title, item.code)
        item.code = chosen.body
        item.save()
        messages.success(request, "That version is back. The one it replaced is in the history.")
        return finished(request, reverse("snippet", args=[pk]))
    shown = old.filter(pk=request.GET["version"]).first() \
        if request.GET.get("version", "").isdigit() else None
    return render(request, "developer/snippet.html", {
        "snippet": item, "versions": old[:20], "shown": shown,
        "code": shown.body if shown else item.code})
