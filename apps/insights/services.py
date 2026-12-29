"""Numbers for the dashboard, analytics and reports. All of them come from saved records."""
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Min, Q
from django.utils import timezone

from apps.academics.models import Semester
from apps.core.dates import (day_bounds, longest_streak, parse_day, span, streak, today)
from apps.developer.models import CodingProblem
from apps.finance.services import by_category, total
from apps.personal.models import Goal, Habit
from apps.personal.services import habit_stats
from apps.planner.models import Task
from apps.study.models import FocusSession
from apps.study.services import WORK, minutes_by_day

WEIGHTS = {"tasks": 40, "study": 35, "habits": 25}
SCORE_HELP = (
    "Each day has up to three parts: tasks finished out of tasks due or planned that day (40), "
    "study time against your daily target (35), and daily habits kept (25). A part with nothing "
    "to measure is left out and the others are scaled up to 100. A day with no parts has no score.")


def current_semester(user):
    now = today()
    rows = Semester.objects.mine(user)
    return rows.filter(start__lte=now, end__gte=now).first() or rows.filter(end__lt=now).first()


def chosen_range(request):
    """(first day, last day, name) from the filter bar."""
    now, name = today(), request.GET.get("range", "7")
    if name == "today":
        return now, now, name
    if name == "30":
        return now - timedelta(days=29), now, name
    if name == "year":
        return now.replace(month=1, day=1), now, name
    if name == "semester":
        semester = current_semester(request.user)
        if semester:
            return semester.start, max(semester.start, min(now, semester.end)), name
    if name == "custom":
        first, last = parse_day(request.GET.get("from")), parse_day(request.GET.get("to"))
        if first and last and first <= last and (last - first).days <= 731:
            return first, last, name
    return now - timedelta(days=6), now, "7"


def daily_scores(user, first, last):
    """{day: {"score", "tasks", "study", "habits"}} with None where nothing was measured."""
    begin, finish = day_bounds(first, last)
    planned, done = defaultdict(set), defaultdict(set)
    for task in Task.objects.mine(user).exclude(status="cancelled").filter(
            Q(due_at__gte=begin, due_at__lt=finish) |
            Q(scheduled_start__gte=begin, scheduled_start__lt=finish) |
            Q(completed_at__gte=begin, completed_at__lt=finish) |
            Q(top_day__range=(first, last))).distinct():
        finished_on = timezone.localtime(task.completed_at).date() if task.completed_at else None
        days = {timezone.localtime(m).date() for m in (task.due_at, task.scheduled_start) if m}
        days |= {task.top_day} if task.top_day else set()
        if finished_on:
            done[finished_on].add(task.pk)
            # Finished early: it counts on the day it was done, not as missing later.
            days = {d for d in days if d < finished_on} | {finished_on}
        for day in days:
            planned[day].add(task.pk)
    minutes = minutes_by_day(user, first, last)
    habits = [(h, habit_stats(h, today())) for h in Habit.objects.mine(user).filter(
        frequency="daily").prefetch_related("logs")]
    target = user.preferences.daily_study_minutes
    # Study counts from the first day the timer was used, whichever dates are shown.
    began = FocusSession.objects.mine(user).filter(kind__in=WORK).aggregate(
        at=Min("started_at"))["at"]
    began = began and timezone.localtime(began).date()
    result = {}
    for day in span(first, last):
        parts = {}
        if planned[day]:
            parts["tasks"] = len(done[day] & planned[day]) * 100 / len(planned[day])
        if target and began and day >= began:
            parts["study"] = min(100, minutes.get(day, 0) * 100 / target)
        alive = [s for h, s in habits if timezone.localtime(h.created_at).date() <= day
                 or day in s["amounts"]]
        if alive:
            parts["habits"] = sum(day in s["met"] for s in alive) * 100 / len(alive)
        weight = sum(WEIGHTS[p] for p in parts)
        result[day] = {"score": round(sum(WEIGHTS[p] * v for p, v in parts.items()) / weight)
                       if weight and day <= today() else None, **parts}
    return result


def summary(user, first, last):
    """Everything on the analytics page and in reports for these days."""
    begin, finish = day_bounds(first, last)
    scores = daily_scores(user, first, last)
    known = [s["score"] for s in scores.values() if s["score"] is not None]
    minutes = minutes_by_day(user, first, last)
    sessions = list(FocusSession.objects.mine(user).filter(
        kind__in=WORK, started_at__gte=begin, started_at__lt=finish).exclude(
        finished_at=None).select_related("course"))
    subjects, hours = Counter(), [0] * 24
    for session in sessions:
        subjects[session.course.code if session.course else "No course"] += session.seconds
        hours[timezone.localtime(session.started_at).hour] += session.seconds
    done = list(Task.objects.mine(user).filter(completed_at__gte=begin, completed_at__lt=finish))
    measured = [t for t in done if t.actual_minutes]
    problems = list(CodingProblem.objects.mine(user).filter(day__range=(first, last)))
    goals = Goal.objects.mine(user)
    best_hour = max(range(24), key=lambda h: hours[h]) if any(hours) else None
    return {
        "first": first, "last": last, "scores": scores,
        "average_score": round(sum(known) / len(known)) if known else None,
        "minutes": minutes, "study_total": sum(minutes.values()),
        "sessions": len(sessions),
        "session_average": round(sum(s.seconds for s in sessions) / 60 / len(sessions))
        if sessions else 0,
        "subjects": [(name, s // 60) for name, s in subjects.most_common()],
        "hours": [s // 60 for s in hours], "best_hour": best_hour,
        "done": len(done),
        "pending": Task.objects.mine(user).exclude(status__in=Task.CLOSED).count(),
        "overdue": Task.objects.mine(user).exclude(status__in=Task.CLOSED).filter(
            due_at__lt=timezone.now()).count(),
        "estimated": sum(t.estimate_minutes for t in measured),
        "actual": sum(t.actual_minutes for t in measured), "measured": len(measured),
        "problems": len(problems), "solved": sum(p.solved for p in problems),
        "coding_minutes": sum(p.minutes for p in problems),
        "goals_done": goals.filter(completed_at__gte=begin, completed_at__lt=finish).count(),
        "goals_open": goals.filter(done=False).count(),
        "income": total(user, "income", first, last),
        "expense": total(user, "expense", first, last),
        "spending": by_category(user, first, last)}


def records(user):
    """Personal bests from everything recorded so far."""
    everything = minutes_by_day(user, parse_day("1970-01-02"), today())
    coding = Counter(CodingProblem.objects.mine(user).filter(solved=True).values_list(
        "day", flat=True))
    longest = FocusSession.objects.mine(user).filter(kind__in=WORK).order_by("-seconds").first()
    best_day = max(everything, key=everything.get, default=None)
    return {"study_streak": streak(everything, today()),
            "best_study_streak": longest_streak(everything),
            "best_day": best_day, "best_day_minutes": everything.get(best_day, 0),
            "coding_streak": streak(coding, today()), "best_coding_streak": longest_streak(coding),
            "longest_session": longest.seconds // 60 if longest else 0}
