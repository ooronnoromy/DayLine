"""Every record type in Dayline, described once.

The list pages, forms, filters, archive, undo, search, export and REST API are all
built from this file, so each type behaves the same way everywhere.
"""
from dataclasses import dataclass, field
from typing import Callable

from django.apps import apps as django_apps
from django.urls import reverse


@dataclass
class Module:
    key: str
    model_name: str
    title: str
    fields: list
    icon: str = "file"
    search: tuple = ()
    filters: tuple = ()
    detail: Callable = lambda o: ""        # second line in lists
    side: Callable = lambda o: ""          # short text on the right
    toggle: str = ""                       # a yes/no field shown as a tick box
    page: str = ""                         # url name of its own page, if it has one
    object_page: str = ""                  # url name of the page for one record
    parent: str = ""                       # belongs to another record, not listed alone
    empty: str = ""
    singular: str = ""
    related: tuple = field(default_factory=tuple)

    @property
    def model(self):
        return django_apps.get_model(self.model_name)

    @property
    def one(self):
        return self.singular or str(self.model._meta.verbose_name)

    @property
    def url(self):
        return reverse(self.page) if self.page else reverse("list", args=[self.key])

    def link(self, obj):
        if self.object_page:
            return reverse(self.object_page, args=[obj.pk])
        return reverse("edit", args=[self.key, obj.pk])


def when(moment, fmt="%a %d %b, %H:%M"):
    from django.utils import timezone
    if not moment:
        return ""
    if hasattr(moment, "hour"):
        moment = timezone.localtime(moment)
    return moment.strftime(fmt)


def day(value):
    return value.strftime("%a %d %b") if value else ""


def join(*parts):
    return " · ".join(str(p) for p in parts if p not in (None, ""))


def amount(value):
    return f"{value:,.2f}"


MODULES = [
    # ---------- planner ----------
    Module("tasks", "planner.Task", "Tasks", [
        "title", "description", "status", "priority", "due_at", "remind_at", "start_date",
        "estimate_minutes", "progress", "scheduled_start", "scheduled_end", "top_day", "repeat",
        "category", "tags", "course", "project", "depends_on"],
        "list-checks", ("title", "description"),
        ("status", "priority", "category", "course", "project", "tags"),
        lambda t: join(t.get_status_display(), t.course, t.project,
                       t.due_at and "due " + when(t.due_at)),
        lambda t: t.get_priority_display(), page="tasks", object_page="task",
        related=("course", "project")),
    Module("subtasks", "planner.Subtask", "Subtasks", ["task", "title", "done"],
           parent="task", toggle="done"),
    Module("events", "planner.Event", "Events", [
        "title", "kind", "start", "end", "all_day", "location", "category", "repeat",
        "repeat_until", "remind_minutes", "notes"], "calendar", ("title", "notes", "location"),
        ("kind", "category"), lambda e: join(when(e.start), e.location, e.get_repeat_display()
                                             if e.repeat else ""),
        lambda e: e.get_kind_display(), page="calendar"),
    Module("reminders", "notify.Reminder", "Reminders", ["title", "at", "repeat", "note"],
           "alarm-clock", ("title", "note"), ("repeat",),
           lambda r: join(when(r.at), r.get_repeat_display() if r.repeat else "", r.note),
           page="reminders", singular="reminder"),
    Module("event-changes", "planner.EventChange", "Moved events",
           ["event", "day", "cancelled", "start", "end"], parent="event"),
    Module("reviews", "planner.DayReview", "Day reviews",
           ["day", "rating", "went_well", "to_improve", "tomorrow"], "sunset",
           ("went_well", "to_improve", "tomorrow"), (),
           lambda r: r.went_well[:120], lambda r: r.get_rating_display() or "",
           empty="Finish a day in My Day and its review is kept here."),
    Module("templates", "planner.DayTemplate", "Day templates", ["name"], "layout-template",
           ("name",), (), lambda t: f"{len(t.blocks)} blocks",
           empty="Save a day you like as a template from My Day."),
    Module("categories", "core.Category", "Categories", ["name"], "folder", ("name",)),
    Module("tags", "core.Tag", "Tags", ["name"], "tag", ("name",)),
    # ---------- academics ----------
    Module("scales", "academics.GradeScale", "Grading scales", ["name", "retake_rule"],
           "scale", ("name",), (), lambda s: s.get_retake_rule_display(), object_page="scale",
           singular="grading scale",
           empty="Copy the grade table from your university's official policy."),
    Module("bands", "academics.GradeBand", "Grades",
           ["scale", "letter", "min_percent", "points", "passing"], parent="scale",
           singular="grade"),
    Module("semesters", "academics.Semester", "Semesters", ["name", "start", "end", "scale"],
           "graduation-cap", ("name",), (), lambda s: f"{s.start:%d %b %Y} to {s.end:%d %b %Y}",
           page="university"),
    Module("courses", "academics.Course", "Courses", [
        "semester", "code", "title", "credits", "faculty", "faculty_contact", "room",
        "min_attendance", "target_percent", "final_grade", "retake_of", "notes"],
        "book-open", ("code", "title", "faculty"), ("semester",),
        lambda c: join(c.title, c.semester, c.faculty), lambda c: f"{c.credits:g} credits",
        object_page="course", related=("semester",)),
    Module("materials", "academics.Material", "Course materials",
           ["course", "title", "url", "notes"], "library", ("title", "notes"), ("course",),
           lambda m: join(m.course, m.url), related=("course",)),
    Module("class-slots", "academics.ClassSlot", "Weekly classes",
           ["course", "kind", "weekday", "start", "end", "room"], "clock", (), ("course", "kind"),
           lambda s: join(s.get_kind_display(), s.room), page="routine", singular="weekly class",
           related=("course",)),
    Module("class-changes", "academics.ClassChange", "Cancelled and makeup classes",
           ["course", "kind", "day", "slot", "start", "end", "room", "reason"], "repeat",
           ("reason",), ("course", "kind"), lambda c: join(c.reason, c.room),
           singular="class change", related=("course", "slot")),
    Module("attendance", "academics.Attendance", "Attendance",
           ["course", "slot", "day", "status"], "user-check", (), ("course", "status"),
           singular="attendance record", related=("course", "slot")),
    Module("assignments", "academics.Assignment", "Assignments", [
        "course", "title", "details", "due_at", "submission_url", "done", "marks", "out_of"],
        "file-text", ("title", "details"), ("course", "done"),
        lambda a: join(a.course, "due " + when(a.due_at)),
        lambda a: f"{a.marks:g} / {a.out_of:g}" if a.marks is not None and a.out_of else "",
        toggle="done", related=("course",),
        empty="Add your next assignment and Dayline counts down to it."),
    Module("exams", "academics.Exam", "Exams and quizzes",
           ["course", "kind", "title", "starts_at", "minutes", "room", "notes"],
           "file-clock", ("title", "notes"), ("course", "kind"),
           lambda e: join(e.course, e.get_kind_display(), when(e.starts_at), e.room),
           page="exams", object_page="exam", singular="exam or quiz", related=("course",)),
    Module("syllabus", "academics.SyllabusItem", "Syllabus", ["exam", "title", "done"],
           parent="exam", toggle="done", singular="topic"),
    Module("components", "academics.Component", "Marking scheme",
           ["course", "name", "weight", "best_of"], parent="course", singular="marking part"),
    Module("marks", "academics.Mark", "Marks", ["component", "title", "score", "out_of"],
           parent="component"),
    # ---------- developer ----------
    Module("problems", "developer.CodingProblem", "Coding tracker", [
        "title", "url", "platform", "difficulty", "topic", "language", "day", "solved",
        "attempts", "minutes", "review_on", "notes"], "code", ("title", "topic", "notes"),
        ("platform", "difficulty", "solved", "topic"),
        lambda p: join(p.platform, p.topic, p.language, day(p.day)),
        lambda p: p.get_difficulty_display(), toggle="solved", page="coding",
        singular="problem"),
    Module("projects", "developer.Project", "Projects", [
        "name", "kind", "status", "description", "stack", "repository", "website", "deadline",
        "documentation"], "folder-kanban", ("name", "description", "stack"), ("kind", "status"),
        lambda p: join(p.get_kind_display(), p.stack), lambda p: p.get_status_display(),
        object_page="project", empty="Start with the project you are working on now."),
    Module("milestones", "developer.Milestone", "Milestones", ["project", "title", "due", "done"],
           parent="project", toggle="done"),
    Module("issues", "developer.Issue", "Project board",
           ["project", "kind", "title", "status", "description"], parent="project",
           singular="card"),
    Module("roadmaps", "developer.Roadmap", "Learning roadmaps", ["name", "description"],
           "map", ("name", "description"), page="roadmaps", object_page="roadmap",
           singular="roadmap"),
    Module("steps", "developer.RoadmapStep", "Roadmap steps",
           ["roadmap", "module", "title", "resource", "done"], parent="roadmap", toggle="done",
           singular="step"),
    Module("snippets", "developer.Snippet", "Code snippets",
           ["title", "language", "code", "description", "tags", "favourite"], "braces",
           ("title", "code", "description"), ("language", "tags", "favourite"),
           lambda s: s.get_language_display(), page="snippets", object_page="snippet",
           singular="snippet"),
    # ---------- study ----------
    Module("sessions", "study.FocusSession", "Study sessions",
           ["kind", "course", "task", "project", "started_at", "finished_at"], "timer", (),
           ("kind", "course"), lambda s: join(s.course, s.task, when(s.started_at)),
           lambda s: f"{s.seconds // 60} min" if s.finished_at else "Running",
           singular="study session", related=("course", "task")),
    Module("decks", "study.Deck", "Flashcard decks", ["name", "course"], "layers", ("name",),
           ("course",), page="decks", object_page="deck", singular="deck",
           related=("course",)),
    Module("cards", "study.Flashcard", "Flashcards", ["deck", "front", "back", "due", "interval"],
           parent="deck", search=("front", "back")),
    # ---------- personal ----------
    Module("habits", "personal.Habit", "Habits",
           ["name", "kind", "frequency", "times_per_week", "target", "unit", "remind_at"],
           "sprout", ("name",), ("kind", "frequency"), page="habits"),
    Module("habit-logs", "personal.HabitLog", "Habit records", ["habit", "day", "amount"],
           parent="habit"),
    Module("goals", "personal.Goal", "Goals", [
        "title", "horizon", "description", "target_date", "progress", "tasks", "habits", "done"],
        "target", ("title", "description"), ("horizon", "done"), toggle="done", page="goals",
        object_page="goal"),
    Module("goal-steps", "personal.GoalStep", "Goal milestones", ["goal", "title", "done"],
           parent="goal", toggle="done", singular="milestone"),
    Module("notes", "personal.Note", "Notes",
           ["title", "body", "parent", "course", "pinned", "favourite"], "notebook-pen",
           ("title", "body"), ("course", "pinned", "favourite"), page="notes",
           object_page="note", related=("course",)),
    Module("journal", "personal.JournalEntry", "Journal", [
        "day", "mood", "diary", "gratitude", "achievements", "challenges", "lessons",
        "intentions"], "book-heart", page="journal"),
    # ---------- finance ----------
    Module("transactions", "finance.Transaction", "Income and expenses",
           ["kind", "amount", "category", "day", "note"], "wallet", ("note",),
           ("kind", "category"), lambda t: join(t.category if t.note else "", day(t.day)),
           lambda t: ("+" if t.kind == "income" else "−") + amount(t.amount), page="finance",
           singular="transaction"),
    Module("budgets", "finance.Budget", "Budgets", ["category", "amount"], "piggy-bank",
           side=lambda b: amount(b.amount)),
    Module("savings", "finance.SavingsGoal", "Savings goals",
           ["name", "target", "saved", "target_date"], "landmark", ("name",), (),
           lambda s: f"{amount(s.saved)} of {amount(s.target)}"),
    Module("recurring", "finance.Recurring", "Subscriptions and fees",
           ["name", "kind", "amount", "category", "every", "next_due", "active"],
           "refresh-cw", ("name",), ("kind", "active"),
           lambda r: join(r.get_kind_display(), r.get_every_display(), "due " + day(r.next_due)),
           lambda r: amount(r.amount), singular="regular payment"),
    Module("debts", "finance.Debt", "Lent and borrowed",
           ["direction", "person", "amount", "returned", "due", "note"], "hand-coins",
           ("person", "note"), ("direction",),
           lambda d: join(d.get_direction_display(), d.due and "due " + day(d.due), d.note),
           lambda d: f"{amount(d.left)} left", singular="loan"),
    # ---------- wellness ----------
    Module("wellness", "wellness.WellnessLog", "Wellness log", [
        "day", "sleep_hours", "water_glasses", "exercise_minutes", "steps", "screen_minutes",
        "mood", "note"], "heart-pulse", ("note",), page="wellness", singular="wellness log"),
    Module("wellness-goals", "wellness.WellnessGoal", "Wellness goals", ["measure", "amount"],
           "heart-pulse", side=lambda g: f"{g.amount:g}"),
]
BY_KEY = {m.key: m for m in MODULES}


def for_object(obj):
    label = obj._meta.label
    return next(m for m in MODULES if m.model_name == label)


# Order matters when restoring a backup: records come after the ones they point to.
BACKUP_ORDER = [
    "categories", "tags", "scales", "bands", "semesters", "courses", "projects", "tasks",
    "subtasks", "events", "event-changes", "reviews", "templates", "materials", "class-slots",
    "class-changes", "attendance", "assignments", "exams", "syllabus", "components", "marks",
    "problems", "milestones", "issues", "roadmaps", "steps", "snippets", "sessions", "decks",
    "cards", "habits", "habit-logs", "goals", "goal-steps", "notes", "journal", "recurring",
    "transactions", "budgets", "savings", "debts", "wellness", "wellness-goals", "reminders"]
