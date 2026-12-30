"""Fills one account with example records, so every page has something to show.

    python manage.py sample_data --email you@example.com
    python manage.py sample_data --email you@example.com --remove

Only an account without its own records can be filled. --remove erases every record in an
account that this command filled, also records added later, so use a separate account.
"""

import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.academics.models import (Assignment, Attendance, ClassSlot, Component, Course, Exam,
                                   GradeBand, GradeScale, Mark, Semester, SyllabusItem)
from apps.accounts.models import User
from apps.core.models import Tag
from apps.core.registry import MODULES
from apps.developer.models import (CodingProblem, Issue, Milestone, Project, Roadmap,
                                   RoadmapStep, Snippet)
from apps.finance.models import Budget, Debt, Recurring, SavingsGoal, Transaction
from apps.notify.models import Reminder
from apps.personal.models import Goal, GoalStep, Habit, HabitLog, JournalEntry, Note
from apps.planner.models import Event, Subtask, Task
from apps.study.models import Deck, Flashcard, FocusSession
from apps.wellness.models import WellnessGoal, WellnessLog

MARK = "sample-data"  # a tag that shows the account was filled by this command


class Command(BaseCommand):
    help = "Fill an account with example records, or remove them again."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--remove", action="store_true")

    @transaction.atomic
    def handle(self, *args, email, remove, **options):
        user = User.objects.filter(email__iexact=email).first()
        if not user:
            raise CommandError(f"No account uses {email}. Sign up first.")
        filled = Tag.objects.of(user).filter(name=MARK).exists()
        if remove:
            if not filled:
                raise CommandError("This account was not filled by sample_data. Nothing removed.")
            for module in MODULES:
                module.model.objects.of(user).delete()
            self.stdout.write(self.style.SUCCESS("The example records are gone."))
            return
        if any(m.model.objects.of(user).exists() for m in MODULES):
            raise CommandError("This account already has records. Use a new account.")
        with timezone.override(user.preferences.timezone):
            Filler(user).run()
        self.stdout.write(self.style.SUCCESS(f"Example records were added for {user.email}."))


class Filler:
    def __init__(self, user):
        self.user = user
        self.today = timezone.localdate()
        self.random = random.Random(7)

    def add(self, model, **values):
        return model.objects.create(user=self.user, **values)

    def at(self, days, hour, minute=0):
        return timezone.make_aware(datetime.combine(self.today + timedelta(days),
                                                    time(hour, minute)))

    def run(self):
        self.tag = self.add(Tag, name=MARK)
        self.university()
        self.developer()
        self.planner()
        self.personal()
        self.study()
        self.money()

    def university(self):
        scale = self.add(GradeScale, name="Example scale (replace with your own)")
        bands = {}
        for letter, percent, points in (("A", 90, "4.0"), ("A-", 85, "3.7"), ("B+", 80, "3.3"),
                                        ("B", 75, "3.0"), ("C", 60, "2.0"), ("F", 0, "0")):
            bands[letter] = self.add(GradeBand, scale=scale, letter=letter, min_percent=percent,
                                     points=Decimal(points), passing=letter != "F")
        past = self.add(Semester, name="Last semester", scale=scale,
                        start=self.today - timedelta(200), end=self.today - timedelta(70))
        for code, title, letter in (("CSE203", "Data Structures", "A-"),
                                    ("MAT203", "Linear Algebra", "B+"),
                                    ("CSE210", "Computer Architecture", "A")):
            self.add(Course, semester=past, code=code, title=title, credits=3,
                     final_grade=bands[letter])
        now = self.add(Semester, name="This semester", scale=scale,
                       start=self.today - timedelta(48), end=self.today + timedelta(62))
        self.courses = [self.add(
            Course, semester=now, code=code, title=title, credits=3, room=room,
            min_attendance=70, target_percent=85) for code, title, room in (
                ("CSE303", "Database Management", "BC 6012"),
                ("CSE316", "Operating Systems", "BC 7015"),
                ("CSE309", "Web Applications", "Lab 3"),
                ("ENG202", "Technical Writing", "MK 4008"))]
        for number, course in enumerate(self.courses):
            for weekday in ((6, 1), (0, 2), (6, 1), (0, 2))[number]:
                hour = (9, 11, 13, 14)[number]
                slot = self.add(ClassSlot, course=course, weekday=weekday, start=time(hour, 30),
                                end=time(hour + 1, 45), room=course.room,
                                kind="lab" if number == 2 else "class")
                for back in range(1, 46):
                    day = self.today - timedelta(back)
                    if day.weekday() == weekday:
                        self.add(Attendance, course=course, slot=slot, day=day,
                                 status=self.random.choices(["present", "late", "absent"],
                                                            [8, 1, 1.5])[0])
            quizzes = self.add(Component, course=course, name="Quizzes", weight=20, best_of=2)
            midterm = self.add(Component, course=course, name="Midterm", weight=30)
            self.add(Component, course=course, name="Final", weight=40)
            self.add(Component, course=course, name="Assignments", weight=10)
            for quiz in (1, 2, 3):
                self.add(Mark, component=quizzes, title=f"Quiz {quiz}", out_of=10,
                         score=self.random.randint(6, 10))
            self.add(Mark, component=midterm, title="Midterm", out_of=50,
                     score=self.random.randint(34, 47))
        database, systems, web, writing = self.courses
        for course, title, days in ((database, "ER diagram for the library system", 2),
                                    (web, "Login page with validation", 5),
                                    (writing, "Draft report, 1200 words", 8)):
            self.add(Assignment, course=course, title=title, due_at=self.at(days, 23, 59))
        self.add(Assignment, course=systems, title="Shell script lab", done=True,
                 due_at=self.at(-3, 23, 59), marks=18, out_of=20)
        quiz = self.add(Exam, course=systems, title="CPU scheduling quiz", minutes=30,
                        starts_at=self.at(4, 11, 30), room="BC 7015")
        final = self.add(Exam, course=database, kind="final", title="Database final",
                         minutes=120, starts_at=self.at(40, 10))
        for exam, topics in ((quiz, ["FCFS and SJF", "Round robin", "Priority scheduling"]),
                             (final, ["Normal forms", "SQL joins", "Transactions", "Indexing"])):
            for number, topic in enumerate(topics):
                self.add(SyllabusItem, exam=exam, title=topic, done=number == 0)

    def developer(self):
        topics = [("Arrays", "easy"), ("Hash tables", "easy"), ("Two pointers", "medium"),
                  ("Trees", "medium"), ("Graphs", "hard"), ("Dynamic programming", "hard")]
        for back in range(120):
            if self.random.random() < .45 or back < 5:
                topic, level = self.random.choice(topics)
                self.add(CodingProblem, title=f"{topic} practice {120 - back}", topic=topic,
                         difficulty=level, day=self.today - timedelta(back), language="Python",
                         minutes=self.random.randint(15, 60),
                         solved=self.random.random() < .88,
                         review_on=self.today if back == 7 else None)
        self.project = self.add(
            Project, name="Hall room finder", kind="university", stack="Django, PostgreSQL",
            description="Helps students find a free seat in the halls.",
            deadline=self.today + timedelta(30),
            documentation="## Setup\n\n1. Create a virtual environment\n2. Run the migrations")
        self.add(Project, name="Personal website", kind="portfolio", stack="HTML, CSS")
        for title, days, done in (("Database design", -5, True), ("Search page", 10, False),
                                  ("Demo", 28, False)):
            self.add(Milestone, project=self.project, title=title, done=done,
                     due=self.today + timedelta(days))
        for title, kind, status in (("Filter by gender and floor", "feature", "todo"),
                                    ("Empty search shows an error", "bug", "doing"),
                                    ("Room model", "task", "done")):
            self.add(Issue, project=self.project, title=title, kind=kind, status=status)
        roadmap = self.add(Roadmap, name="System design basics")
        for number, title in enumerate(("Client and server", "Caching", "Load balancing",
                                        "Queues")):
            self.add(RoadmapStep, roadmap=roadmap, module="Foundations", title=title,
                     done=number < 2)
        self.add(Snippet, title="Binary search", language="python", favourite=True, code=(
            "def binary_search(items, target):\n    low, high = 0, len(items) - 1\n"
            "    while low <= high:\n        middle = (low + high) // 2\n"
            "        if items[middle] == target:\n            return middle\n"
            "        if items[middle] < target:\n            low = middle + 1\n"
            "        else:\n            high = middle - 1\n    return -1"))

    def planner(self):
        database, systems, web, writing = self.courses
        tasks = [("Revise CPU scheduling", 1, "planned", systems, 2, 90),
                 ("Fix the empty search bug", 2, "doing", None, 3, 60),
                 ("Read chapter 7, normal forms", 2, "planned", database, 1, 50),
                 ("Collect three sources for the report", 3, "inbox", writing, 6, 45),
                 ("Return library books", 3, "inbox", None, -1, 20),
                 ("Update CV", 4, "hold", None, 14, 60)]
        for number, (title, priority, status, course, days, minutes) in enumerate(tasks):
            task = self.add(Task, title=title, priority=priority, status=status, course=course,
                            due_at=self.at(days, 18), estimate_minutes=minutes,
                            project=self.project if number == 1 else None,
                            top_day=self.today if number < 3 else None, position=number)
            task.tags.add(self.tag)
            if number == 0:
                for title in ("Draw Gantt charts", "Solve last year's quiz"):
                    self.add(Subtask, task=task, title=title)
                task.scheduled_start, task.scheduled_end = self.at(0, 16), self.at(0, 17, 30)
                task.save()
        for back in range(20):
            for _ in range(self.random.randint(0, 3)):
                done = self.at(-back, self.random.randint(9, 20)) if back else timezone.now()
                self.add(Task, title=self.random.choice(
                    ("Lecture notes", "Lab practice", "Email the lecturer", "Laundry")),
                    status="done", progress=100, completed_at=done, due_at=done,
                    estimate_minutes=30, actual_minutes=self.random.randint(20, 50))
        self.add(Event, title="Lunch", kind="break", start=self.at(0, 13), end=self.at(0, 13, 45),
                 repeat="daily")
        self.add(Event, title="Evening walk", start=self.at(0, 18), end=self.at(0, 18, 40),
                 repeat="weekdays")
        self.add(Event, title="Programming club", location="Room 205", start=self.at(2, 16),
                 end=self.at(2, 17, 30), repeat="weekly")
        self.add(Reminder, title="Return the library book", at=self.at(1, 17))

    def personal(self):
        habits = [("Solve one coding problem", "", 1), ("Read 20 pages", "pages", 20),
                  ("Sleep before midnight", "", 1), ("Drink water", "glasses", 8)]
        self.habits = []
        for name, unit, target in habits:
            habit = self.add(Habit, name=name, unit=unit, target=target)
            self.habits.append(habit)
            for back in range(100):
                if self.random.random() < .72 or 0 < back < 5:
                    self.add(HabitLog, habit=habit, amount=target,
                             day=self.today - timedelta(back))
        goal = self.add(Goal, title="CGPA above 3.6 this semester", horizon="semester",
                        target_date=self.today + timedelta(62))
        for number, title in enumerate(("Quizzes above 80%", "Midterms above 75%",
                                        "Finish every assignment")):
            self.add(GoalStep, goal=goal, title=title, done=number == 0)
        coding = self.add(Goal, title="Solve 100 problems", horizon="yearly", progress=55)
        coding.habits.add(self.habits[0])
        self.add(Note, title="Normal forms", course=self.courses[0], pinned=True, body=(
            "# Normal forms\n\n- **1NF**: every value is atomic\n- **2NF**: no partial "
            "dependency\n- **3NF**: no transitive dependency\n\n| Form | Removes |\n|---|---|\n"
            "| 2NF | partial dependency |\n| 3NF | transitive dependency |\n\n"
            "```sql\nSELECT name FROM student WHERE id = 7;\n```\n\n"
            "Average cost: $O(\\log n)$"))
        self.add(Note, title="Project ideas", body="- [ ] Bus tracker\n- [x] Hall room finder")
        self.add(JournalEntry, day=self.today - timedelta(1), mood=4,
                 diary="Finished the database lab.", gratitude="A quiet library")

    def study(self):
        for back in range(45):
            for _ in range(self.random.randint(0, 3)):
                start = self.at(-back, self.random.choice((8, 10, 15, 20, 21)))
                minutes = self.random.choice((25, 25, 50))
                if start + timedelta(minutes=minutes) < timezone.now():
                    self.add(FocusSession, course=self.random.choice(self.courses),
                             planned_seconds=minutes * 60, seconds=minutes * 60,
                             started_at=start, finished_at=start + timedelta(minutes=minutes))
        deck = self.add(Deck, name="Operating systems", course=self.courses[1])
        for front, back in (("What is a deadlock?", "Processes wait for each other forever."),
                            ("What does round robin need?", "A time quantum."),
                            ("What is thrashing?", "More paging than real work.")):
            self.add(Flashcard, deck=deck, front=front, back=back, due=self.today)

    def money(self):
        first = self.today.replace(day=1)
        self.add(Transaction, kind="income", category="Income", amount=15000, day=first,
                 note="Tutoring and allowance")
        for back in range(60):
            for _ in range(self.random.randint(0, 2)):
                category, low, high = self.random.choice(
                    (("Food", 80, 260), ("Transport", 30, 150), ("Books", 150, 600),
                     ("Entertainment", 100, 400)))
                self.add(Transaction, category=category, day=self.today - timedelta(back),
                         amount=self.random.randint(low, high))
        self.add(Budget, category="", amount=12000)
        self.add(Budget, category="Food", amount=5000)
        self.add(Recurring, name="Home internet", amount=800, category="Internet",
                 next_due=self.today + timedelta(6))
        self.add(Recurring, name="Semester fee, second part", kind="tuition", amount=30000,
                 category="University", every="once", next_due=self.today + timedelta(20))
        self.add(SavingsGoal, name="New laptop", target=80000, saved=22000,
                 target_date=self.today + timedelta(240))
        self.add(Debt, direction="lent", person="Classmate", amount=500)
        for back in range(10):
            self.add(WellnessLog, day=self.today - timedelta(back), mood=self.random.randint(3, 5),
                     sleep_hours=Decimal(self.random.choice(("6.5", "7", "7.5", "8"))),
                     water_glasses=self.random.randint(5, 9), steps=self.random.randint(3000, 9000))
        self.add(WellnessGoal, measure="water_glasses", amount=8)
