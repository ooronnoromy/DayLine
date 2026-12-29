import csv
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.academics.models import Assignment, Exam
from apps.academics.services import cgpa
from apps.academics.views import courses_of
from apps.core.dates import day_bounds, heat_cells, parse_day, span, streak, today, week_of
from apps.developer.models import CodingProblem, Project
from apps.finance.services import by_category, month_bounds, total
from apps.personal.models import Goal, Habit, Note
from apps.personal.services import goal_progress, habit_stats
from apps.planner.models import Task
from apps.planner.services import agenda, classes_between, day_progress, open_tasks, urgency
from apps.study.services import elapsed, minutes_by_day, running, study_minutes

from .services import (SCORE_HELP, chosen_range, current_semester, daily_scores, records,
                       summary)

# Written for Dayline, so nobody is misquoted.
QUOTES = [
    "Small steps still arrive.", "Begin with the part you understand.",
    "One finished thing beats five started ones.", "Rest is part of the plan.",
    "Read the error message twice.", "Slow practice makes fast work.",
    "Leave the page better than you found it.", "Ask the simple question first.",
    "A quiet hour is worth a busy day.", "Write it down and free your mind.",
    "Yesterday is data, not a verdict.", "Solve the small case, then the large one.",
    "Do the next right thing.", "Consistency is a kind of talent."]

WIDGETS = [  # key, title, columns out of 6
    ("schedule", "Today's schedule", 3), ("priorities", "Top three", 3),
    ("deadlines", "Upcoming deadlines", 2), ("study", "Study hours", 2), ("focus", "Focus timer", 2),
    ("productivity", "This week", 4), ("semester", "Semester", 2),
    ("classes", "Next classes", 2), ("assignments", "Pending assignments", 2),
    ("exams", "Exams and quizzes", 2), ("overdue", "Overdue", 2), ("habits", "Habits today", 2),
    ("goals", "Goals", 2), ("coding", "Coding activity", 4), ("projects", "Active projects", 2),
    ("expenses", "This month's spending", 3), ("notes", "Quick notes", 3),
    ("quote", "A thought for today", 6)]


def greeting():
    hour = timezone.localtime().hour
    return "Good morning" if 4 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 \
        else "Good evening"


@login_required
def dashboard(request):
    user, prefs, day, now = request.user, request.user.preferences, today(), timezone.now()
    entries = agenda(user, day, day)
    tasks = list(open_tasks(user).select_related("course", "project"))
    first, last = week_of(day, prefs.week_start)
    minutes = minutes_by_day(user, day - timedelta(days=365), day)
    scores = daily_scores(user, first, last)
    done, planned = day_progress(user, day)
    semester = current_semester(user)
    begin, finish = month_bounds(day)
    problems = list(CodingProblem.objects.mine(user).filter(solved=True).values_list(
        "day", flat=True))
    solved = {}
    for solved_on in problems:
        solved[solved_on] = solved.get(solved_on, 0) + 1
    exams = list(Exam.objects.mine(user).filter(starts_at__gte=now).select_related("course")[:4])
    assignments = list(Assignment.objects.mine(user).filter(done=False)
                       .select_related("course")[:5])
    upcoming = sorted(
        [{"title": f"{a.course.code} {a.title}", "when": a.due_at, "obj": a, "kind": "Assignment"}
         for a in assignments if a.due_at >= now]
        + [{"title": f"{e.course.code} {e.title}", "when": e.starts_at, "obj": e,
            "kind": e.get_kind_display()} for e in exams]
        + [{"title": t.title, "when": t.due_at, "obj": t, "kind": "Task"}
           for t in tasks if t.due_at and t.due_at >= now], key=lambda x: x["when"])[:6]
    habits = [habit_stats(h, day, prefs.week_start) for h in
              Habit.objects.mine(user).prefetch_related("logs")]
    goals = list(Goal.objects.mine(user).filter(done=False).prefetch_related(
        "steps", "tasks", "habits__logs")[:4])
    for goal in goals:
        goal.percent = goal_progress(goal, day, prefs.week_start)
    projects = list(Project.objects.mine(user).filter(status="active").prefetch_related(
        "issues", "milestones")[:4])
    for project in projects:
        parts = [i.status == "done" for i in project.issues.all() if not i.deleted_at] \
            + [m.done for m in project.milestones.all() if not m.deleted_at]
        project.percent = sum(parts) * 100 / len(parts) if parts else 0
    session = running(user)
    classes = [c for c in classes_between(user, day, day + timedelta(days=7)) if c["end"] > now]
    overdue = sorted((t for t in tasks if t.due_at and t.due_at < now), key=lambda t: t.due_at)
    left = sum(e["busy"] and e["end"] > now for e in entries)
    parts = [f"{left} thing{'s' * (left != 1)} left on today's schedule" if left
             else "Nothing left on today's schedule"]
    if overdue:
        parts.append(f"{len(overdue)} overdue task{'s' * (len(overdue) != 1)}")
    if upcoming and upcoming[0]["when"] < now + timedelta(days=2):
        parts.append(f"{upcoming[0]['title']} is next to finish")
    month_spent = total(user, "expense", begin, finish)
    order = {key: n for n, key in enumerate(prefs.widget_order)}
    widgets = sorted(({"key": k, "title": t, "size": s, "template": f"dashboard/{k}.html",
                       "hidden": k in prefs.widget_hidden}
                      for k, t, s in WIDGETS), key=lambda w: order.get(w["key"], 99))
    semester_courses = list(courses_of(user).filter(semester=semester)) if semester else []
    value, credits = cgpa(list(courses_of(user)), semester.scale.retake_rule
                          if semester and semester.scale else "best")
    return render(request, "dashboard/dashboard.html", {
        "greeting": greeting(), "overview": ". ".join(parts) + ".", "widgets": widgets,
        "arranging": request.GET.get("arrange") == "1", "day": day, "now": now,
        "entries": [e for e in entries if e["end"] > now or e["type"] in ("due", "assignment")][:7]
        or entries[-4:], "done": done, "planned": planned,
        "percent": round(done * 100 / planned) if planned else 0,
        "top": sorted((t for t in tasks if t.top_day == day), key=lambda t: t.priority)[:3],
        "ideas": sorted(tasks, key=lambda t: urgency(t, day))[:3],
        "classes": classes[:4], "assignments": assignments, "exams": exams, "overdue": overdue[:5],
        "overdue_count": len(overdue), "upcoming": upcoming, "semester": semester,
        "semester_percent": max(0, min(100, (day - semester.start).days * 100
                                       / ((semester.end - semester.start).days or 1)))
        if semester else 0, "semester_courses": semester_courses, "cgpa": value,
        "semester_credits": sum(c.credits for c in semester_courses), "earned_credits": credits,
        "study_today": minutes.get(day, 0), "study_week": study_minutes(user, first, last),
        "study_percent": minutes.get(day, 0) * 100 / (prefs.daily_study_minutes or 1),
        "study_streak": streak(minutes, day),
        "projects": projects, "coding_cells": heat_cells(solved, day, 26, prefs.week_start),
        "coding_streak": streak(solved, day),
        "coding_week": sum(n for d, n in solved.items() if first <= d <= day),
        "habits": habits, "habits_done": sum(h["done_today"] for h in habits), "goals": goals,
        "month_spent": month_spent, "month_income": total(user, "income", begin, finish),
        "month_categories": [{**c, "percent": c["total"] * 100 / month_spent}
                             for c in by_category(user, begin, finish)[:4]],
        "session": session, "session_state": session and {
            "elapsed": elapsed(session), "planned": session.planned_seconds,
            "paused": bool(session.paused_at)},
        "notes": Note.objects.mine(user)[:4], "quote": QUOTES[day.toordinal() % len(QUOTES)],
        "chart": {"labels": [d.strftime("%a") for d in scores], "name": "Score", "unit": "",
                  "values": [s["score"] for s in scores.values()], "max": 100},
        "has_scores": any(s["score"] is not None for s in scores.values())})


def bars(labels, values, name, unit="", **extra):
    return {"labels": labels, "values": values, "name": name, "unit": unit, **extra}


@login_required
def analytics(request):
    user = request.user
    first, last, chosen = chosen_range(request)
    data = summary(user, first, last)
    days = span(first, last)
    # Long ranges are shown by week, so the bars stay readable.
    step = 1 if len(days) <= 31 else 7
    groups = [days[n:n + step] for n in range(0, len(days), step)]
    labels = [g[0].strftime("%d %b") for g in groups]

    def score(group):
        known = [data["scores"][d]["score"] for d in group if data["scores"][d]["score"] is not None]
        return round(sum(known) / len(known)) if known else None
    solved = {}
    for day in CodingProblem.objects.mine(user).filter(solved=True).values_list("day", flat=True):
        solved[day] = solved.get(day, 0) + 1
    begin, finish = day_bounds(first, last)
    spent = {}
    for entry in agenda(user, first, min(last, first + timedelta(days=61)), False):
        if entry["busy"] or entry["type"] == "task":
            kind = {"class": "Classes", "makeup": "Classes", "task": "Tasks", "exam": "Exams",
                    }.get(entry["type"], entry["group"].capitalize())
            spent[kind] = spent.get(kind, 0) + int(
                (entry["end"] - entry["start"]).total_seconds() // 60)
    rows = [habit_stats(h, today(), user.preferences.week_start) for h in
            Habit.objects.mine(user).prefetch_related("logs")]
    habits = [{"habit": r["habit"], "days": sum(first <= d <= last for d in r["met"])}
              for r in rows]
    semesters = {}
    for course in courses_of(user).order_by("semester__start"):
        semesters.setdefault(course.semester, []).append(course)
    academic, so_far = [], []
    for semester, group in semesters.items():
        so_far += group
        academic.append((semester.name, cgpa(group, "all")[0], cgpa(
            so_far, semester.scale.retake_rule if semester.scale else "best")[0]))
    return render(request, "insights/analytics.html", {
        **data, "chosen": chosen, "ranges": [
            ("today", "Today"), ("7", "Last 7 days"), ("30", "Last 30 days"),
            ("semester", "This semester"), ("year", "This year"), ("custom", "Own dates")], "score_help": SCORE_HELP, "records": records(user),
        "score_chart": bars(labels, [score(g) for g in groups], "Score", max=100),
        "study_chart": bars(labels, [sum(data["minutes"].get(d, 0) for d in g) for g in groups],
                            "Study time", "min"),
        "hour_chart": bars([f"{h:02d}" for h in range(24)], data["hours"], "Study time", "min"),
        "subject_chart": bars([n for n, _ in data["subjects"]], [m for _, m in data["subjects"]],
                              "Study time", "min", flat=True),
        "time_chart": bars(list(spent), list(spent.values()), "Planned time", "min", flat=True),
        "money_chart": bars([c["category"] for c in data["spending"]],
                            [float(c["total"]) for c in data["spending"]], "Spent",
                            user.preferences.symbol, flat=True),
        "cells": heat_cells(solved, today(), week_start=user.preferences.week_start),
        "habits": habits, "days": len(days), "academic": academic, "by_week": step == 7,
        "completed": Task.objects.mine(user).filter(
            Q(due_at__gte=begin, due_at__lt=finish), status="done").count()})


def report_range(request):
    prefs = request.user.preferences
    kind = "month" if request.GET.get("kind") == "month" else "week"
    day = parse_day(request.GET.get("day"), today())
    first, last = month_bounds(day) if kind == "month" else week_of(day, prefs.week_start)
    return kind, first, last


@login_required
def reports(request):
    kind, first, last = report_range(request)
    data = summary(request.user, first, last)
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="dayline-{kind}-{first}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["date", "productivity score", "study minutes"])
        for day, score in data["scores"].items():
            writer.writerow([day, "" if score["score"] is None else score["score"],
                             data["minutes"].get(day, 0)])
        writer.writerow([])
        for name in ("done", "pending", "overdue", "study_total", "sessions", "problems",
                     "solved", "goals_done", "income", "expense"):
            writer.writerow([name.replace("_", " "), data[name]])
        for name, spent in data["subjects"]:
            writer.writerow([f"study: {name}".replace("=", ""), spent])
        for row in data["spending"]:
            writer.writerow([f"spent: {row['category']}", row["total"]])
        return response
    begin, finish = day_bounds(first, last)
    return render(request, "insights/reports.html", {
        **data, "kind": kind, "previous": first - timedelta(days=1),
        "following": last + timedelta(days=1), "score_help": SCORE_HELP,
        "finished_tasks": Task.objects.mine(request.user).filter(
            completed_at__gte=begin, completed_at__lt=finish)[:40],
        "habits": [(s["habit"], sum(first <= d <= last for d in s["met"])) for s in (
            habit_stats(h, today()) for h in
            Habit.objects.mine(request.user).prefetch_related("logs"))],
        "days": [(d, s["score"], data["minutes"].get(d, 0)) for d, s in data["scores"].items()]})
