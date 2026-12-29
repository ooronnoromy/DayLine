"""Dayline Assistant. Built-in rules do the work; an AI provider is optional.

Every request ends in an answer or a Proposal. Nothing is changed until it is applied.
"""
import json
import re
from datetime import timedelta
from datetime import time as clock_time

import requests
from django.conf import settings
from django.utils import timezone

from apps.academics.models import Assignment, Course, Exam
from apps.core.dates import at, today, week_of
from apps.insights.services import summary
from apps.planner.models import Event, Task
from apps.planner.services import (agenda, conflicts, free_time, open_tasks, round_up,
                                   suggest_day, suggest_move, urgency)
from apps.study.models import Deck, Flashcard

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10, "half": 0.5}
NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(NUMBERS) + r")"
MAX_ACTIONS = 40
HELP = ("I did not understand that. Try “Schedule two hours of CSE316 study tomorrow”, “Plan my "
        "day”, “Plan my week”, “Create a seven-day plan for my midterm”, “Show my incomplete "
        "assignments”, “Summarise my week”, “Find conflicts”, or “Add task finish lab report by "
        "Friday 5pm urgent”.")


def number(text):
    return NUMBERS[text] if text in NUMBERS else float(text)


# ---------- understanding plain sentences ----------

def read_day(text):
    """(day, text without it). Understands today, tomorrow, weekdays, dates, 'in 3 days'."""
    now = today()
    for pattern, days in ((r"\bday after tomorrow\b", 2), (r"\btomorrow\b", 1),
                          (r"\b(?:today|tonight)\b", 0)):
        if re.search(pattern, text, re.I):
            return now + timedelta(days=days), re.sub(pattern, " ", text, flags=re.I)
    match = re.search(rf"\bin {NUMBER} (day|week)s?\b", text, re.I)
    if match:
        days = int(number(match[1].lower()) * (7 if match[2].lower() == "week" else 1))
        return now + timedelta(days=min(days, 730)), text.replace(match[0], " ")
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if match:
        from apps.core.dates import parse_day
        return parse_day(match[1]), text.replace(match[0], " ")
    match = re.search(r"\b(next )?(" + "|".join(WEEKDAYS) + r")\b", text, re.I)
    if match:
        ahead = (WEEKDAYS.index(match[2].lower()) - now.weekday()) % 7 or 7
        return now + timedelta(days=ahead), text.replace(match[0], " ")
    return None, text


def read_time(text):
    """(time, text without it). Understands 5pm, 5:30 pm, 17:30 and 'at 9'."""
    match = re.search(r"\b(?:at )?(\d{1,2})(?::(\d{2}))? ?(am|pm)\b", text, re.I) \
        or re.search(r"\b(?:at )?(\d{1,2}):(\d{2})\b()", text) \
        or re.search(r"\bat (\d{1,2})\b()()", text, re.I)
    if not match:
        return None, text
    hour, minute, half = int(match[1]), int(match[2] or 0), (match[3] or "").lower()
    if half and not 1 <= hour <= 12 or hour > 23 or minute > 59:
        return None, text
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    return clock_time(hour, minute), text.replace(match[0], " ")


def read_length(text):
    """(minutes, text without it)."""
    match = re.search(rf"\b(?:for )?{NUMBER}(?:-| )?(?:an )?(hours?|hrs?|h|minutes?|mins?|m)\b"
                      rf"(?: and {NUMBER} (?:minutes?|mins?))?", text, re.I)
    if not match:
        return None, text
    amount = number(match[1].lower())
    minutes = amount * 60 if match[2].lower().startswith("h") else amount
    minutes += number(match[3].lower()) if match[3] else 0
    return max(5, min(720, int(minutes))), text.replace(match[0], " ")


def find_course(user, text):
    flat = re.sub(r"[\s-]", "", text).lower()
    for course in Course.objects.mine(user).select_related("semester").order_by(
            "-semester__start"):
        if re.sub(r"[\s-]", "", course.code).lower() in flat \
                or course.title.lower() in text.lower():
            return course
    return None


def tidy(text):
    text = re.sub(r"\b(?:by|on|at|due|for|before)\b\s*(?=$|,|\b(?:by|on|at|due|for|before)\b)",
                  " ", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" ,.")
    text = re.sub(r"\s+(?:by|on|at|due|for|before)$", "", text, flags=re.I)
    return text[:1].upper() + text[1:]


def read_task(user, text):
    """A task from one line, such as 'finish lab report by friday 5pm urgent #lab ~45m'."""
    text = re.sub(r"^\s*(?:please\s+)?(?:add|create|new)?\s*(?:a\s+)?(?:task|todo)?\s*(?:to\s+|:)?",
                  "", text, count=1, flags=re.I) or text
    priority = Task._meta.get_field("priority").default
    match = re.search(r"\b(urgent|high priority|low priority)\b|!(urgent|high|medium|low)\b",
                      text, re.I)
    if match:
        priority = {"u": 1, "h": 2, "m": 3, "l": 4}[(match[1] or match[2])[0].lower()]
        text = text.replace(match[0], " ")
    minutes, text = read_length(text.replace("~", " "))
    day, text = read_day(text)
    clock, text = read_time(text)
    course = find_course(user, text)
    if clock and not day:
        day = today() if at(today(), clock) > timezone.now() else today() + timedelta(days=1)
    due = at(day, clock or clock_time(23, 59)) if day else None
    return {"do": "task", "title": tidy(text)[:200] or "New task", "priority": int(priority),
            "minutes": minutes or 30, "due": due.isoformat() if due else None,
            "course": course.pk if course else None}


# ---------- answers and proposals ----------

def answer(text, rows=()):
    return {"text": text, "rows": list(rows), "actions": []}


def block(title, start, end, **extra):
    return {"do": "event", "title": title[:200], "kind": "study", "start": start.isoformat(),
            "end": end.isoformat(), **extra}


def find_slot(user, day, minutes, clock=None, taken=()):
    """The first free gap that fits, or the asked time if it is free."""
    entries = agenda(user, day, day + timedelta(days=1), False) + [
        {"busy": True, "start": a, "end": b} for a, b in taken]
    length = timedelta(minutes=minutes)
    after = timezone.now() if day == today() else None
    for start, end in free_time(user, day, entries, after):
        start = round_up(start)
        if clock:
            wanted = at(day, clock)
            if start <= wanted and wanted + length <= end:
                return wanted, wanted + length
        elif start + length <= end:
            return start, start + length
    return None


def schedule(user, text):
    minutes, rest = read_length(text)
    day, rest = read_day(rest)
    clock, rest = read_time(rest)
    day, minutes = day or today(), minutes or 60
    course = find_course(user, rest)
    title = tidy(re.sub(r"\b(schedule|plan|book|block|of|to|time|for|please)\b", " ", rest,
                        flags=re.I)) or "Study"
    parts, left, taken = [], minutes, []
    while left > 0:  # long sessions are easier in pieces of up to 90 minutes
        size = left if clock or left <= 120 else 90
        slot = find_slot(user, day, size, clock, taken)
        if not slot:
            break
        parts.append(slot)
        taken.append((slot[0], slot[1] + timedelta(minutes=15)))
        left -= size
    if left > 0:
        if clock:
            free = find_slot(user, day, minutes)
            hint = f" {timezone.localtime(free[0]):%H:%M} is free." if free else ""
            return answer(f"{clock:%H:%M} on {day:%A} is not free for {minutes} minutes.{hint}")
        return answer(f"There is not enough free time on {day:%A %d %B}.")
    return {"text": f"{title}, {day:%A %d %B}.", "rows": [], "actions": [
        block(title, a, b, course=course.pk if course else None) for a, b in parts]}


def plan_day(user, day):
    plan = suggest_day(user, day)
    if not plan["blocks"]:
        return answer("There are no open tasks that fit into your free time on "
                      f"{day:%A %d %B}. Add tasks with a time estimate first.")
    skipped = [f"{x['task'].title}: {x['why']}" for x in plan["left_out"][:8]]
    return {"text": f"A plan for {day:%A %d %B}." + (" Left out:" if skipped else ""),
            "rows": skipped, "actions": [
                {"do": "plan", "task": b["task"].pk, "title": b["task"].title,
                 "start": b["start"].isoformat(), "end": b["end"].isoformat()}
                for b in plan["blocks"]]}


def plan_week(user):
    """One pass over seven days. Each task is placed once, on the first day it fits."""
    tasks = sorted(open_tasks(user).filter(scheduled_start=None),
                   key=lambda t: urgency(t, today()))
    actions, taken, load = [], {}, {}
    for task in tasks:
        need = min(120, max(15, task.estimate_minutes - task.actual_minutes))
        for offset in range(7):
            day = today() + timedelta(days=offset)
            if task.due_at and day > timezone.localtime(task.due_at).date() and offset:
                break
            if load.get(day, 0) + need > 240 or task.start_date and task.start_date > day:
                continue
            slot = find_slot(user, day, need, taken=taken.get(day, []))
            if slot:
                taken.setdefault(day, []).append((slot[0], slot[1] + timedelta(minutes=10)))
                load[day] = load.get(day, 0) + need
                actions.append({"do": "plan", "task": task.pk, "title": task.title,
                                "start": slot[0].isoformat(), "end": slot[1].isoformat()})
                break
    if not actions:
        return answer("There are no unplanned tasks to place this week.")
    return {"text": "A plan around your classes, with at most four hours of tasks a day.",
            "rows": [], "actions": actions[:MAX_ACTIONS]}


def exam_plan(user, text):
    match = re.search(rf"\b{NUMBER}[- ]days?\b", text, re.I)
    days = max(1, min(30, int(number(match[1].lower())))) if match else 7
    exams = Exam.objects.mine(user).filter(starts_at__gt=timezone.now()).select_related("course")
    course = find_course(user, text)
    if course:
        exams = exams.filter(course=course)
    for kind in ("midterm", "final", "quiz", "viva", "presentation", "lab"):
        if kind in text.lower() and exams.filter(kind=kind).exists():
            exams = exams.filter(kind=kind)
            break
    exam = exams.first()
    if not exam:
        return answer("There is no upcoming exam like that. Add it under Exams and quizzes first.")
    topics = [s.title for s in exam.syllabus.all() if not s.done and not s.deleted_at]
    last = timezone.localtime(exam.starts_at).date() - timedelta(days=1)
    first = max(today(), last - timedelta(days=days - 1))
    if last < first:
        first = last = today()
    dates = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    actions, missed = [], []
    study_days = max(1, len(dates) - 1)
    for position, day in enumerate(dates):
        if position == len(dates) - 1 and len(dates) > 1:
            what = "full revision and practice"
        elif topics:
            low = position * len(topics) // study_days
            high = max(low + 1, (position + 1) * len(topics) // study_days)
            what = ", ".join(topics[low:high])
        else:
            what = f"part {position + 1}"
        slot = find_slot(user, day, 90)
        if slot:
            actions.append(block(f"{exam.course.code} {exam.title}: {what}", *slot,
                                 course=exam.course_id))
        else:
            missed.append(f"{day:%a %d %b}: no free 90 minutes")
    if not actions:
        return answer("There is no free time before that exam.", missed)
    return {"text": f"Study plan for {exam.course.code} {exam.title} on "
                    f"{timezone.localtime(exam.starts_at):%A %d %B}.",
            "rows": missed, "actions": actions}


def find_conflicts(user):
    actions, rows = [], []
    for offset in range(7):
        day = today() + timedelta(days=offset)
        entries = agenda(user, day, day, False)
        for one, other in conflicts(entries):
            rows.append(f"{day:%a %d %b}: {one['title']} and {other['title']}")
            loose = next((e for e in (other, one) if e["type"] == "task"), None)
            free = loose and suggest_move(user, loose, entries)
            if free and all(a["task"] != loose["id"] for a in actions):
                actions.append({"do": "plan", "task": loose["id"], "title": loose["title"],
                                "start": free[0].isoformat(), "end": free[1].isoformat()})
    if not rows:
        return answer("Nothing overlaps in the next seven days.")
    return {"text": "These overlap." + (" I can move the tasks:" if actions else
            " None of them are tasks I can move, so please change one yourself."),
            "rows": rows, "actions": actions}


def week_summary(user):
    first, last = week_of(today(), user.preferences.week_start)
    data = summary(user, first, min(last, today()))
    rows = [f"Tasks finished: {data['done']}", f"Tasks overdue: {data['overdue']}",
            f"Study time: {data['study_total'] // 60}h {data['study_total'] % 60}m of "
            f"{user.preferences.weekly_study_minutes // 60}h target",
            f"Coding problems solved: {data['solved']}"]
    if data["average_score"] is not None:
        rows.append(f"Average productivity score: {data['average_score']}")
    if data["subjects"]:
        rows.append(f"Most studied: {data['subjects'][0][0]}")
    return answer(f"Your week since {first:%A %d %B}:", rows)


def prioritise(user):
    tasks = sorted(open_tasks(user), key=lambda t: urgency(t, today()))[:10]
    if not tasks:
        return answer("You have no open tasks.")
    return answer("In this order, by deadline and priority:", [
        f"{t.title} ({t.get_priority_display().lower()}"
        + (f", due {timezone.localtime(t.due_at):%a %d %b}" if t.due_at else "") + ")"
        for t in tasks])


def workload(user):
    rows, heavy = [], []
    for offset in range(7):
        day = today() + timedelta(days=offset)
        minutes = sum(int((e["end"] - e["start"]).total_seconds() // 60)
                      for e in agenda(user, day, day, False) if e["busy"])
        rows.append(f"{day:%a %d %b}: {minutes // 60}h {minutes % 60}m planned")
        if minutes > 540:
            heavy.append(day.strftime("%A"))
    return answer(f"{', '.join(heavy)} looks too full. Move something to a lighter day." if heavy
                  else "No day in the next week has more than nine hours planned.", rows)


def break_down(user, text):
    """Fixed steps, honestly generic. The AI provider can do better when it is on."""
    name = tidy(re.sub(r"\b(break|split|divide|down|up|my|the|into|smaller|small|tasks?|steps?|"
                       r"project|please)\b", " ", text, flags=re.I)) or "Project"
    steps = ["Write down what it must do", "Sketch the design and data", "Set up the project",
             "Build the most important part", "Build the rest", "Test and fix problems",
             "Write the documentation and submit"]
    return {"text": f"Seven usual steps for {name}. Edit them after adding.", "rows": [],
            "actions": [{"do": "task", "title": f"{name}: {s.lower()}"[:200], "priority": 3,
                         "minutes": 60, "due": None, "course": None} for s in steps]}


def by_rules(user, text):
    low = text.lower()
    if re.search(r"\bconflicts?\b|\boverlap|\bclash", low):
        return find_conflicts(user)
    if re.search(r"\b(summari[sz]e|summary|how was)\b", low):
        return week_summary(user)
    if re.search(r"\b(show|list|what)\b.*\bassignments?\b", low) \
            or re.search(r"\b(incomplete|pending) assignments?\b", low):
        items = Assignment.objects.mine(user).filter(done=False).select_related("course")
        return answer("Assignments to finish:" if items else "All assignments are submitted.",
                      [f"{a.course.code} {a.title}, due {timezone.localtime(a.due_at):%a %d %b %H:%M}"
                       for a in items])
    if re.search(r"\b(prioriti[sz]e|what should i do|most important)\b", low):
        return prioritise(user)
    if re.search(r"\b(workload|too much|overloaded|busy)\b", low):
        return workload(user)
    if re.search(r"\b(break|split|divide)\b.*\b(tasks?|steps?|down)\b", low):
        return break_down(user, text)
    if re.search(r"\b(plan|preparation|prepare|revision|study schedule)\b", low) and re.search(
            r"\b(exam|midterm|final|quiz|viva|presentation)\b", low):
        return exam_plan(user, text)
    if re.search(r"\bplan (my |the |this )?week\b", low):
        return plan_week(user)
    if re.search(r"\bplan\b.*\b(day|today|tomorrow|" + "|".join(WEEKDAYS) + r")\b", low) \
            and not read_length(low)[0]:
        return plan_day(user, read_day(low)[0] or today())
    if re.search(r"\b(schedule|book|block|plan)\b", low):
        return schedule(user, text)
    if re.search(r"^\s*(please )?(add|create|new|remind me to|task)\b", low):
        item = read_task(user, re.sub(r"remind me to", "", text, flags=re.I))
        return {"text": "A new task:", "rows": [], "actions": [item]}
    return answer(HELP)


# ---------- optional AI provider ----------

class AIError(Exception):
    pass


def ai_ready(user):
    return bool(settings.AI_API_KEY and settings.AI_MODEL and user.preferences.ai_enabled)


def ask_ai(system, text):
    try:
        response = requests.post(
            f"{settings.AI_BASE_URL}/chat/completions", timeout=40,
            headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
            json={"model": settings.AI_MODEL, "messages": [
                {"role": "system", "content": system}, {"role": "user", "content": text}]})
        response.raise_for_status()
        reply = response.json()["choices"][0]["message"]["content"]
        return json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
        raise AIError(type(error).__name__)


def by_ai(user, text):
    """Sends the request, open task titles, busy times and course codes. Nothing else."""
    first = today()
    context = {
        "now": timezone.localtime().isoformat(timespec="minutes"),
        "awake": [str(user.preferences.wake_time), str(user.preferences.sleep_time)],
        "courses": [{"id": c.pk, "code": c.code, "title": c.title}
                    for c in Course.objects.mine(user)[:30]],
        "open_tasks": [{"id": t.pk, "title": t.title, "priority": t.priority,
                        "due": t.due_at and timezone.localtime(t.due_at).isoformat(),
                        "minutes": t.estimate_minutes} for t in open_tasks(user)[:40]],
        "busy": [[timezone.localtime(e["start"]).isoformat(), timezone.localtime(
            e["end"]).isoformat()] for e in agenda(user, first, first + timedelta(days=7), False)
            if e["busy"]]}
    data = ask_ai(
        "You help a student plan. Reply with one JSON object: {\"text\": short answer, "
        "\"actions\": [...]}. Allowed actions: {\"do\":\"task\",\"title\",\"priority\":1-4,"
        "\"minutes\",\"due\":ISO or null,\"course\":id or null}, {\"do\":\"event\",\"title\","
        "\"kind\":\"study\",\"start\":ISO,\"end\":ISO}, {\"do\":\"plan\",\"task\":id,\"title\","
        "\"start\":ISO,\"end\":ISO}. Avoid busy times. Never delete anything. Context: "
        + json.dumps(context), text)
    actions = [a for a in (check_action(user, a) for a in data.get("actions") or []) if a]
    return {"text": str(data.get("text", ""))[:2000], "rows": [], "actions": actions[:MAX_ACTIONS]}


def check_action(user, action):
    """Keep only well-formed actions about this student's own records."""
    from apps.core.dates import parse_moment
    if not isinstance(action, dict):
        return None
    title = str(action.get("title") or "")[:200]
    start, end = (parse_moment(str(action.get(k) or "")) for k in ("start", "end"))
    course = action.get("course")
    if not isinstance(course, int) or not Course.objects.mine(user).filter(pk=course).exists():
        course = None
    if action.get("do") == "task" and title:
        priority, minutes = action.get("priority"), action.get("minutes")
        due = parse_moment(str(action.get("due") or ""))
        return {"do": "task", "title": title, "course": course,
                "priority": priority if priority in (1, 2, 3, 4) else 3,
                "minutes": minutes if isinstance(minutes, int) and 5 <= minutes <= 1440 else 30,
                "due": due.isoformat() if due else None}
    if not (start and end and timedelta(0) < end - start <= timedelta(hours=16)):
        return None
    times = {"start": start.isoformat(), "end": end.isoformat()}
    if action.get("do") == "event" and title:
        return {"do": "event", "title": title, "kind": "study", "course": course, **times}
    if action.get("do") == "plan" and isinstance(action.get("task"), int):
        task = Task.objects.mine(user).filter(pk=action["task"]).first()
        return task and {"do": "plan", "task": task.pk, "title": task.title, **times}
    return None


def respond(user, text):
    """(result, source). Falls back to the rules whenever the provider fails."""
    if ai_ready(user):
        try:
            return by_ai(user, text), "ai"
        except AIError:
            result = by_rules(user, text)
            result["text"] = "The AI provider did not answer, so the built-in rules did. " \
                + result["text"]
            return result, "rules"
    return by_rules(user, text), "rules"


def apply(proposal, chosen):
    """Carry out the ticked actions of a proposal, after checking each one again."""
    user, count, placed = proposal.user, 0, set()
    for position, action in enumerate(proposal.actions):
        action = check_action(user, action) if position in chosen else None
        if not action:
            continue
        if action["do"] == "task":
            Task.objects.create(user=user, title=action["title"], priority=action["priority"],
                                estimate_minutes=action["minutes"], due_at=action["due"],
                                course_id=action["course"], status=Task.Status.PLANNED)
        elif action["do"] == "event" or action["task"] in placed:
            Event.objects.create(user=user, title=action["title"], kind=Event.Kind.STUDY,
                                 start=action["start"], end=action["end"])
        else:
            placed.add(action["task"])
            task = Task.objects.mine(user).get(pk=action["task"])
            task.scheduled_start, task.scheduled_end = action["start"], action["end"]
            if task.status == Task.Status.INBOX:
                task.status = Task.Status.PLANNED
            task.save()
        count += 1
    proposal.applied_at = timezone.now()
    proposal.save(update_fields=["applied_at", "updated_at"])
    return count


# ---------- flashcards from a note ----------

def cards_from_text(text):
    """Finds 'Term: meaning' lines, 'Q:/A:' pairs, and headings with a paragraph."""
    cards = re.findall(r"^\s*Q[:.]\s*(.+)\n\s*A[:.]\s*(.+)$", text, re.M | re.I)
    rest = re.sub(r"^\s*[QA][:.].*$", "", text, flags=re.M | re.I)
    cards += [(a.strip(" *-"), b.strip()) for a, b in re.findall(
        r"^[-*\s]*\**([^:\n*|`#]{2,60})\**\s*(?::|–|—)\s+(.{4,300})$", rest, re.M)]
    cards += re.findall(r"^#{1,4}\s+(.+)\n+([^#\n|`\-*:][^\n:]{20,400})$", rest, re.M)
    return [(a[:300], b[:600]) for a, b in dict.fromkeys(cards)][:40]


def make_flashcards(user, note, use_ai=False):
    cards = []
    if use_ai and ai_ready(user) and user.preferences.ai_share_notes:
        try:
            data = ask_ai('Make up to 20 study flashcards. Reply with JSON only: {"cards": '
                          '[{"front": question, "back": short answer}]}', note.body[:12000])
            cards = [(str(c["front"])[:300], str(c["back"])[:600]) for c in data["cards"][:20]]
        except (AIError, KeyError, TypeError):
            cards = []
    cards = cards or cards_from_text(note.body)
    if not cards:
        return None, 0
    deck, _ = Deck.objects.get_or_create(user=user, name=note.title[:120], deleted_at=None,
                                         archived=False, defaults={"course": note.course})
    known = set(deck.cards.values_list("front", flat=True))
    fresh = [Flashcard(user=user, deck=deck, front=a, back=b, due=today())
             for a, b in cards if a not in known]
    Flashcard.objects.bulk_create(fresh)
    return deck, len(fresh)
