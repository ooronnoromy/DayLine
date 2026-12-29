from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.dates import day_bounds, parse_day, today, week_of
from apps.core.registry import BY_KEY
from apps.core.views import filtered, finished
from apps.insights.services import current_semester
from apps.planner.models import Event
from apps.planner.services import classes_between
from apps.study.models import Flashcard, FocusSession
from apps.study.services import WORK, minutes_by_day, study_minutes

from .models import (Attendance, ClassChange, ClassSlot, Course, Exam, GradeBand, GradeScale,
                     Mark, Semester)
from .services import attendance_summary, average, cgpa, course_marks, needed_gpa


def courses_of(user):
    return Course.objects.mine(user).filter(
        semester__deleted_at=None, semester__archived=False).select_related(
        "semester__scale", "final_grade", "retake_of").prefetch_related(
        "attendance", Prefetch("components__marks", Mark.objects.all()), "semester__scale__bands")


def number(text):
    try:
        value = Decimal(text or "")
        return value if value.is_finite() and 0 <= value <= 1000 else None
    except InvalidOperation:
        return None


@login_required
def university(request):
    user = request.user
    semesters = list(Semester.objects.mine(user))
    chosen = next((s for s in semesters if str(s.pk) == request.GET.get("semester")), None) \
        or current_semester(user) or (semesters[0] if semesters else None)
    courses, progress, events = [], 0, []
    if chosen:
        courses = [{"course": c, "attendance": attendance_summary(c, user.preferences),
                    "marks": course_marks(c)} for c in courses_of(user).filter(semester=chosen)]
        total = (chosen.end - chosen.start).days or 1
        progress = max(0, min(100, (today() - chosen.start).days * 100 / total))
        begin, finish = day_bounds(chosen.start, chosen.end)
        events = Event.objects.mine(user).filter(kind="academic", start__gte=begin,
                                                 start__lt=finish)
    return render(request, "academics/university.html", {
        "semesters": semesters, "chosen": chosen, "courses": courses, "progress": progress,
        "events": events, "credits": sum(c["course"].credits for c in courses),
        "scales": GradeScale.objects.mine(user)})


@login_required
def course(request, pk):
    item = get_object_or_404(Course.objects.of(request.user).select_related(
        "semester__scale", "final_grade").prefetch_related(
        "attendance__slot", "components__marks", "semester__scale__bands"), pk=pk)
    minutes = sum(FocusSession.objects.mine(request.user).filter(
        course=item, kind__in=WORK).values_list("seconds", flat=True)) // 60

    def live(rows):
        return rows.filter(deleted_at=None, archived=False)
    return render(request, "academics/course.html", {
        "course": item, "attendance": attendance_summary(item, request.user.preferences),
        "marks": course_marks(item), "slots": live(item.slots), "minutes": minutes,
        "records": live(item.attendance)[:12], "materials": live(item.materials),
        "assignments": live(item.assignments), "exams": live(item.exams),
        "changes": live(item.class_changes).filter(day__gte=today()), "today": today(),
        "statuses": Attendance.Status.choices,
        "notes": BY_KEY["notes"].model.objects.mine(request.user).filter(course=item)[:10]})


@login_required
def routine(request):
    user = request.user
    day = parse_day(request.GET.get("day"), today())
    first, last = week_of(day, user.preferences.week_start)
    entries = classes_between(user, first, last)
    marked = {(a.slot_id, a.day): a for a in Attendance.objects.mine(user).filter(
        day__range=(first, last))}
    columns = defaultdict(list)
    for entry in sorted(entries, key=lambda e: e["start"]):
        entry["slot"] = entry["id"] if entry["type"] == "class" else None
        entry["mark"] = marked.get((entry["slot"], entry["day"]))
        columns[entry["day"]].append(entry)
    changes = ClassChange.objects.mine(user).filter(
        day__range=(first, last), kind="cancelled").select_related("course", "slot")
    for change in changes:
        columns[change.day].append({"cancelled": change})
    return render(request, "academics/routine.html", {
        "columns": [(first + timedelta(days=n), columns[first + timedelta(days=n)])
                    for n in range(7)],
        "today": today(), "previous": first - timedelta(days=7), "following": last + timedelta(days=1),
        "first": first, "last": last, "statuses": Attendance.Status.choices,
        "any": ClassSlot.objects.mine(user).exists(),
        "has_course": Course.objects.mine(user).exists()})


@login_required
@require_POST
def mark_attendance(request):
    item = get_object_or_404(Course.objects.mine(request.user), pk=request.POST.get("course") or 0)
    slot, day = None, parse_day(request.POST.get("day"))
    status = request.POST.get("status")
    if request.POST.get("slot"):
        slot = get_object_or_404(ClassSlot.objects.mine(request.user), pk=request.POST["slot"],
                                 course=item)
    if not day or status not in Attendance.Status.values:
        return HttpResponseBadRequest()
    if day > today():
        messages.error(request, "You can mark attendance once the day has come.")
        return finished(request, reverse("routine"))
    saved = Attendance.objects.of(request.user).filter(course=item, slot=slot, day=day).first()
    if saved and saved.status == status and not saved.deleted_at:
        saved.delete()  # pressing the same button again clears it
    else:
        Attendance.objects.update_or_create(
            user=request.user, course=item, slot=slot, day=day,
            defaults={"status": status, "deleted_at": None, "archived": False})
    return finished(request, reverse("routine"))


@login_required
@require_POST
def cancel_class(request, pk):
    slot = get_object_or_404(ClassSlot.objects.mine(request.user), pk=pk)
    day = parse_day(request.POST.get("day"))
    if not day:
        raise Http404
    ClassChange.objects.get_or_create(user=request.user, course=slot.course, slot=slot, day=day,
                                      kind="cancelled", deleted_at=None)
    messages.success(request, f"{slot.course.code} on {day:%A %d %B} is marked as cancelled.")
    return finished(request, reverse("routine"))


@login_required
def exams(request):
    rows, filters = filtered(request, BY_KEY["exams"], Exam.objects.mine(request.user))
    rows = rows.select_related("course").prefetch_related("syllabus")
    now = timezone.now()
    for exam in rows:
        topics = [s for s in exam.syllabus.all() if not s.deleted_at]
        exam.topics, exam.revised = len(topics), sum(s.done for s in topics)
        exam.percent = exam.revised * 100 / len(topics) if topics else 0
    return render(request, "academics/exams.html", {
        "filters": filters, "upcoming": [e for e in rows if e.starts_at >= now],
        "past": [e for e in reversed(rows) if e.starts_at < now],
        "has_course": Course.objects.mine(request.user).exists()})


@login_required
def exam(request, pk):
    item = get_object_or_404(Exam.objects.of(request.user).select_related("course"), pk=pk)
    topics = item.syllabus.filter(deleted_at=None)
    done = sum(t.done for t in topics)
    begin, _ = day_bounds(today())
    plan = Event.objects.mine(request.user).filter(
        kind="study", start__gte=begin, start__lte=item.starts_at,
        title__startswith=f"{item.course.code} {item.title}")
    return render(request, "academics/exam.html", {
        "exam": item, "topics": topics, "done": done, "plan": plan,
        "percent": done * 100 / len(topics) if topics else 0})


@login_required
def scale(request, pk):
    item = get_object_or_404(GradeScale.objects.of(request.user), pk=pk)
    return render(request, "academics/scale.html", {
        "scale": item, "bands": item.bands.filter(deleted_at=None),
        "used": item.semester_set.filter(deleted_at=None)})


@login_required
def cgpa_page(request):
    user = request.user
    courses = list(courses_of(user).order_by("semester__start", "code"))
    semesters, changed = [], False
    bands = {str(b.pk): b for b in GradeBand.objects.mine(user)}
    scale = next((c.semester.scale for c in reversed(courses) if c.semester.scale), None)
    rule = scale.retake_rule if scale else "best"
    now_value, now_credits = cgpa(courses, rule)
    for item in courses:
        item.original, item.trying = item.final_grade, None
    for item in courses:  # try other grades without saving them
        band = bands.get(request.GET.get(f"try{item.pk}", ""))
        if band and band.scale_id == item.semester.scale_id:
            item.trying, item.final_grade, changed = band.pk, band, True
    by_semester = defaultdict(list)
    for item in courses:
        by_semester[item.semester].append(item)
    running = []
    for semester, group in by_semester.items():
        running += group
        graded = [(c.credits, c.final_grade.points) for c in group if c.final_grade]
        semesters.append({
            "semester": semester, "courses": group, "gpa": average(graded),
            "credits": sum(c.credits for c in group), "cgpa": cgpa(running, rule)[0],
            "bands": [b for b in semester.scale.bands.all() if not b.deleted_at]
            if semester.scale else []})
    value, credits = cgpa(courses, rule)
    target, ahead = number(request.GET.get("target")), number(request.GET.get("ahead"))
    need = needed_gpa(now_value, now_credits, target, ahead) if target and ahead else None
    top = max([b.points for b in bands.values() if scale and b.scale_id == scale.pk], default=None)
    return render(request, "academics/cgpa.html", {
        "semesters": semesters, "cgpa": now_value, "credits": now_credits, "trial": value,
        "changed": changed, "target": target, "ahead": ahead, "need": need, "top": top,
        "impossible": need is not None and top is not None and need > top,
        "scale": scale, "chart": {"labels": [s["semester"].name for s in semesters], "series": [
            {"name": label, "values": [s[key] and round(float(s[key]), 2) for s in semesters]}
            for key, label in (("gpa", "GPA"), ("cgpa", "CGPA"))]}})


@login_required
@require_POST
def set_grade(request, pk):
    item = get_object_or_404(Course.objects.mine(request.user), pk=pk)
    chosen = request.POST.get("grade")
    item.final_grade = get_object_or_404(
        GradeBand.objects.mine(request.user), pk=chosen, scale=item.semester.scale_id) \
        if chosen else None
    item.save(update_fields=["final_grade", "updated_at"])
    messages.success(request, "Grade saved.")
    return finished(request, reverse("cgpa"))


@login_required
def study_planner(request):
    user = request.user
    prefs = user.preferences
    first, last = week_of(today(), prefs.week_start)
    begin, finish = day_bounds(first, last)
    by_course = defaultdict(int)
    for item in FocusSession.objects.mine(user).filter(
            kind__in=WORK, started_at__gte=begin, started_at__lt=finish).select_related("course"):
        by_course[item.course] += item.seconds // 60
    semester = current_semester(user)
    courses = list(Course.objects.mine(user).filter(semester=semester)) if semester else []
    daily, weekly = study_minutes(user, today(), today()), study_minutes(user, first, last)
    return render(request, "academics/study_planner.html", {
        "daily": daily, "weekly": weekly,
        "daily_percent": daily * 100 / (prefs.daily_study_minutes or 1),
        "weekly_percent": weekly * 100 / (prefs.weekly_study_minutes or 1),
        "courses": sorted(({"course": c, "minutes": by_course.get(c, 0)} for c in courses),
                          key=lambda c: c["minutes"]),
        "planned": Event.objects.mine(user).filter(kind="study", end__gte=timezone.now())[:12],
        "exams": Exam.objects.mine(user).filter(starts_at__gte=timezone.now())
        .select_related("course")[:6],
        "cards": Flashcard.objects.mine(user).filter(due__lte=today(), deck__deleted_at=None,
                                                     deck__archived=False).count(),
        "minutes": minutes_by_day(user, first, last)})


