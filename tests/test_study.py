"""University, grades, focus timer, flashcards and coding."""
from decimal import Decimal
from unittest import mock

from django.urls import reverse

from apps.academics.models import (Attendance, ClassChange, ClassSlot, Component, GradeBand,
                                   GradeScale, Mark)
from apps.academics.services import attendance_summary, cgpa, course_marks, needed_gpa
from apps.developer.models import CodingProblem, Roadmap, Snippet
from apps.developer.starters import STARTERS
from apps.planner.models import Task
from apps.planner.services import classes_between
from apps.study.models import Deck, Flashcard, FocusSession
from apps.study.services import elapsed, review, running

from .base import Base, time, timedelta, timezone


class AttendanceTests(Base):
    def attend(self, came, missed, excused=0, needed=75):
        course = self.course(min_attendance=needed)
        states = ["present"] * came + ["absent"] * missed + ["excused"] * excused
        for n, state in enumerate(states):
            Attendance.objects.create(user=self.user, course=course, status=state,
                                      day=self.today - timedelta(n))
        return attendance_summary(course)

    def test_how_many_can_be_missed(self):
        result = self.attend(18, 2, excused=3)
        self.assertEqual((result["percent"], result["held"]), (90.0, 20))
        self.assertEqual(result["can_miss"], 4)  # 18 of 24 is exactly 75%

    def test_how_many_are_needed_to_recover(self):
        result = self.attend(5, 5)
        self.assertTrue(result["low"])
        self.assertEqual(result["must_attend"], 10)  # 15 of 20 is 75%

    def test_no_rule_no_guess(self):
        result = self.attend(1, 9, needed=None)
        self.assertFalse(result["low"])
        self.assertIsNone(result["can_miss"])

    def test_marking_the_same_class_twice_corrects_it(self):
        course = self.course()
        for status in ("present", "absent"):
            self.client.post("/routine/attendance/", {"course": course.pk, "day": self.today,
                                                      "status": status})
        self.assertEqual([a.status for a in Attendance.objects.all()], ["absent"])


class Routine(Base):
    def test_cancelled_and_makeup_classes(self):
        course = self.course()
        slot = ClassSlot.objects.create(user=self.user, course=course, start=time(9),
                                        end=time(10), weekday=self.today.weekday())
        week = (self.today, self.today + timedelta(7))
        self.assertEqual(len(classes_between(self.user, *week)), 2)
        self.client.post(f"/routine/{slot.pk}/cancel/", {"day": self.today})
        self.assertEqual(len(classes_between(self.user, *week)), 1)
        ClassChange.objects.create(user=self.user, course=course, kind="makeup", start=time(15),
                                   day=self.today + timedelta(1), end=time(16))
        self.assertEqual(len(classes_between(self.user, *week)), 2)

    def test_no_classes_outside_the_semester(self):
        course = self.course()
        ClassSlot.objects.create(user=self.user, course=course, start=time(9), end=time(10),
                                 weekday=self.today.weekday())
        late = course.semester.end + timedelta(1)
        self.assertEqual(classes_between(self.user, late, late + timedelta(20)), [])


class Grades(Base):
    def setUp(self):
        super().setUp()
        self.scale = GradeScale.objects.create(user=self.user, name="Test scale")
        self.bands = {letter: GradeBand.objects.create(
            user=self.user, scale=self.scale, letter=letter, min_percent=low,
            points=Decimal(points), passing=letter != "F")
            for letter, low, points in (("A", 90, "4"), ("B", 80, "3"), ("C", 60, "2"),
                                        ("F", 0, "0"))}

    def graded(self, code, letter, credits=3, **extra):
        course = self.course(code=code, **extra)
        course.semester.scale = self.scale
        course.semester.save()
        course.credits, course.final_grade = Decimal(credits), letter and self.bands[letter]
        course.save()
        return course

    def test_no_grading_rules_are_built_in(self):
        GradeScale.objects.all().delete()
        self.client.get("/cgpa/")
        self.assertEqual(GradeBand.objects.count(), 0)

    def test_best_quizzes_and_marks_still_needed(self):
        course = self.graded("CSE1", None)
        course.target_percent = 85
        quizzes = Component.objects.create(user=self.user, course=course, name="Quiz", weight=20,
                                           best_of=2)
        middle = Component.objects.create(user=self.user, course=course, name="Mid", weight=30)
        Component.objects.create(user=self.user, course=course, name="Final", weight=50)
        for score in (4, 8, 10):
            Mark.objects.create(user=self.user, component=quizzes, title="Q", score=score,
                                out_of=10)
        Mark.objects.create(user=self.user, component=middle, title="Mid", score=40, out_of=50)
        marks = course_marks(course)
        self.assertEqual(marks["earned"], Decimal(42))    # 18 of 20, and 24 of 30
        self.assertEqual(marks["predicted"], Decimal(84))
        self.assertEqual(marks["band"].letter, "B")
        self.assertEqual(marks["to_target"], Decimal(86))  # 43 more from the last 50
        self.assertEqual(marks["to_pass"]["need"], Decimal(36))
        states = {t["band"].letter: t["state"] for t in marks["targets"]}
        self.assertEqual(states, {"A": "open", "B": "open", "C": "open", "F": "safe"})

    def test_cgpa_is_weighted_by_credits(self):
        courses = [self.graded("A1", "A", 3), self.graded("B1", "C", 1), self.graded("C1", None)]
        self.assertEqual(cgpa(courses), (Decimal("3.5"), Decimal(4)))
        self.assertEqual(cgpa([]), (None, Decimal(0)))

    def test_retake_rules(self):
        first = self.graded("A1", "B")
        again = self.graded("A2", "C", retake_of=first)
        again.semester.start = self.today
        self.assertEqual(cgpa([first, again], "best")[0], 3)
        self.assertEqual(cgpa([first, again], "latest" if "latest" in dict(
            GradeScale._meta.get_field("retake_rule").choices) else "last")[0], 2)
        self.assertEqual(cgpa([first, again], "all")[0], Decimal("2.5"))

    def test_target(self):
        self.assertEqual(needed_gpa(Decimal(3), Decimal(60), Decimal("3.5"), Decimal(60)), 4)

    def test_what_if_is_not_saved(self):
        course = self.graded("A1", "C")
        page = self.client.get("/cgpa/", {f"try{course.pk}": self.bands["A"].pk})
        self.assertEqual(page.context["trial"], 4)
        self.assertEqual(page.context["cgpa"], 2)
        course.refresh_from_db()
        self.assertEqual(course.final_grade, self.bands["C"])

    def test_grade_must_come_from_the_semesters_scale(self):
        course = self.graded("A1", None)
        strange = GradeBand.objects.create(
            user=self.user, letter="Z", min_percent=1, points=9,
            scale=GradeScale.objects.create(user=self.user, name="Second"))
        self.client.post(f"/courses/{course.pk}/grade/", {"grade": strange.pk})
        course.refresh_from_db()
        self.assertIsNone(course.final_grade)


class Focus(Base):
    def test_time_comes_from_the_server_and_skips_pauses(self):
        now = timezone.now()
        session = FocusSession.objects.create(user=self.user, planned_seconds=1500,
                                              started_at=now - timedelta(minutes=20))
        session.paused_at = now - timedelta(minutes=5)
        session.save()
        self.client.post("/focus/resume/")
        state = self.client.get("/focus/state/").json()
        self.assertAlmostEqual(state["elapsed"], 15 * 60, delta=3)

    def test_finished_while_the_app_was_closed(self):
        task = Task.objects.create(user=self.user, title="Read")
        FocusSession.objects.create(user=self.user, planned_seconds=1500, task=task,
                                    started_at=timezone.now() - timedelta(hours=5))
        self.assertIsNone(running(self.user))
        saved = FocusSession.objects.get()
        self.assertEqual(saved.seconds, 1500)
        self.assertEqual(elapsed(saved), 1500)
        task.refresh_from_db()
        self.assertEqual(task.actual_minutes, 25)

    def test_only_one_timer_runs(self):
        for _ in range(2):
            self.client.post("/focus/start/", {"kind": "focus", "minutes": 25})
        self.assertLessEqual(FocusSession.objects.filter(finished_at=None).count(), 1)

    def test_cards_come_back_later_and_later(self):
        deck = Deck.objects.create(user=self.user, name="OS")
        card = Flashcard.objects.create(user=self.user, deck=deck, front="a", back="b")
        gaps = [review(card, "good").interval for _ in range(4)]
        self.assertEqual(gaps, sorted(gaps))
        self.assertEqual(gaps[:2], [1, 6])
        self.assertGreater(gaps[3], 20)
        self.assertEqual(review(card, "again").interval, 1)
        page = self.client.post("/flashcards/review/", {"card": card.pk, "answer": "bad"})
        self.assertEqual(page.status_code, 404)


class Developer(Base):
    def test_codeforces_import(self):
        def sub(number, verdict):
            return {"creationTimeSeconds": 1750000000 + number, "verdict": verdict,
                    "programmingLanguage": "Python 3", "problem": {
                        "contestId": 4, "index": "A", "name": "Watermelon", "rating": 800,
                        "tags": ["math"]}}
        reply = mock.Mock(status_code=200, ok=True)
        reply.json.return_value = {"status": "OK",
                                   "result": [sub(2, "OK"), sub(1, "WRONG_ANSWER")]}
        with mock.patch("apps.developer.services.requests.get", return_value=reply) as get:
            for _ in range(2):
                self.client.post("/coding/import/", {"handle": "tourist"})
        self.assertIn("codeforces.com", get.call_args[0][0])
        problem = CodingProblem.objects.get()  # the second import adds nothing
        self.assertTrue(problem.solved)
        self.assertEqual(problem.platform, "Codeforces")

    def test_snippet_keeps_old_versions(self):
        item = Snippet.objects.create(user=self.user, title="Loop", code="one")
        self.client.post(reverse("edit", args=["snippets", item.pk]),
                         {"title": "Loop", "language": "python", "code": "two"})
        page = self.client.get(f"/snippets/{item.pk}/")
        version = page.context["versions"][0]
        self.assertEqual(version.body, "one")
        self.client.post(f"/snippets/{item.pk}/", {"version": version.pk})
        item.refresh_from_db()
        self.assertEqual(item.code, "one")

    def test_all_thirteen_roadmaps_can_be_added(self):
        self.assertEqual(len(STARTERS), 13)
        for name in STARTERS:
            self.client.post("/roadmaps/start/", {"name": name})
        self.assertEqual(Roadmap.objects.count(), 13)
