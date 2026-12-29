"""Tasks, calendar, the day planner and the assistant."""
import json
import uuid
from unittest import mock

from django.test import override_settings

from apps.assistant.models import Proposal
from apps.assistant.services import by_rules, read_task
from apps.planner.models import DayTemplate, Event, EventChange, Task
from apps.planner.services import conflicts, events_between, finish_task, suggest_day

from .base import Base, timedelta, timezone


class Tasks(Base):
    def task(self, title="Essay", **extra):
        return Task.objects.create(user=self.user, title=title, **extra)

    def test_one_line_becomes_a_task(self):
        course = self.course()
        self.client.post("/tasks/quick/", {
            "text": "Finish CSE316 lab report tomorrow 5pm urgent 45 min"})
        task = Task.objects.get()
        self.assertEqual((task.priority, task.estimate_minutes, task.course), (1, 45, course))
        self.assertEqual(timezone.localtime(task.due_at), self.moment(1, 17))
        self.assertNotIn("tomorrow", task.title)

    def test_offline_tasks_are_added_once(self):
        items = {"items": [{"text": "Written offline", "client_id": str(uuid.uuid4())}]}
        for _ in range(3):
            reply = self.client.post("/tasks/quick/", items, content_type="application/json")
        self.assertEqual(reply.json()["accepted"], [items["items"][0]["client_id"]])
        self.assertEqual(Task.objects.count(), 1)

    def test_repeating_task_makes_the_next_one(self):
        task = self.task(repeat="weekly", due_at=self.moment(-15), remind_at=self.moment(-15, 11))
        task.subtasks.create(user=self.user, title="Step", done=True)
        following = finish_task(task)
        self.assertEqual(following.due_at, self.moment(6))
        self.assertEqual(following.remind_at, self.moment(6, 11))
        self.assertFalse(following.subtasks.get().done)
        self.assertEqual(task.repeat, "")

    def test_board_and_bulk(self):
        one, two = self.task("One"), self.task("Two")
        self.client.post("/tasks/order/", {"status": "done", "moved": one.pk, "order": [one.pk]},
                         content_type="application/json")
        one.refresh_from_db()
        self.assertEqual((one.status, one.progress), ("done", 100))
        self.client.post("/tasks/bulk/", {"ids": [one.pk, two.pk], "change": "priority:1"})
        self.assertEqual(set(Task.objects.values_list("priority", flat=True)), {1})
        theirs = Task.objects.create(user=self.other, title="Theirs")
        self.client.post("/tasks/bulk/", {"ids": [theirs.pk], "change": "delete"})
        theirs.refresh_from_db()
        self.assertIsNone(theirs.deleted_at)

    def test_unfinished_tasks_move_to_another_day(self):
        task = self.task(scheduled_start=self.moment(-1, 10), scheduled_end=self.moment(-1, 11))
        self.client.post("/carry/", {"day": self.today + timedelta(1)})
        task.refresh_from_db()
        moved = task.top_day or task.start_date or (
            task.scheduled_start and timezone.localtime(task.scheduled_start).date())
        self.assertEqual(moved, self.today + timedelta(1))


class Calendar(Base):
    def event(self, **extra):
        values = {"title": "Club", "start": self.moment(0, 16), "end": self.moment(0, 17)}
        return Event.objects.create(user=self.user, **values | extra)

    def days(self, count=20):
        return [timezone.localtime(e["start"]).date() for e in
                events_between(self.user, self.today, self.today + timedelta(count))]

    def test_repeats(self):
        event = self.event(repeat="weekly", repeat_until=self.today + timedelta(14))
        self.assertEqual(self.days(), [self.today + timedelta(n) for n in (0, 7, 14)])
        event.repeat = "weekdays"
        event.save()
        self.user.preferences.weekend = [4, 5]
        self.user.preferences.save()
        self.assertFalse({d.weekday() for d in self.days()[1:]} & {4, 5})

    def test_moving_one_date_leaves_the_others(self):
        event = self.event(repeat="daily")
        day = self.today + timedelta(2)
        reply = self.client.post("/calendar/move/", {
            "type": "event", "id": event.pk, "day": str(day),
            "start": f"{day}T08:00:00", "end": f"{day}T09:00:00"},
            content_type="application/json")
        self.assertEqual(reply.status_code, 200)
        hours = {timezone.localtime(e["start"]).date(): timezone.localtime(e["start"]).hour
                 for e in events_between(self.user, self.today, self.today + timedelta(4))}
        self.assertEqual(hours[day], 8)  # the student's own clock, not UTC
        self.assertEqual(hours[day + timedelta(1)], 16)
        self.client.post(f"/calendar/skip/{event.pk}/", {"day": str(day)})
        self.assertTrue(EventChange.objects.get().cancelled)
        self.assertNotIn(day, self.days())

    def test_calendar_shows_the_students_clock(self):
        self.event()
        rows = self.client.get("/calendar/data/", {
            "start": f"{self.today}T00:00:00Z",
            "end": f"{self.today + timedelta(1)}T00:00:00Z"}).json()
        self.assertEqual([r["start"] for r in rows], [f"{self.today}T16:00:00"])

    def test_private_address(self):
        self.event()
        self.assertEqual(self.client.get("/calendar/wrong.ics").status_code, 404)
        self.client.post("/settings/secret/calendar/", {"make": "1"})
        self.user.preferences.refresh_from_db()
        key = self.user.preferences.calendar_key
        self.client.logout()
        text = self.client.get(f"/calendar/{key}.ics").content.decode()
        self.assertIn("BEGIN:VEVENT", text)
        self.assertIn("SUMMARY:Club", text)

    def test_templates(self):
        self.event()
        self.client.post(f"/my-day/{self.today}/template/", {"name": "Normal day"})
        template = DayTemplate.objects.get()
        tomorrow = self.today + timedelta(1)
        self.client.post(f"/my-day/{tomorrow}/template/", {"template": template.pk})
        self.assertTrue(Event.objects.filter(start=self.moment(1, 16)).exists())


class PlanMyDay(Base):
    def test_plan_is_realistic(self):
        day = self.today + timedelta(1)
        Event.objects.create(user=self.user, title="Class", start=self.moment(1, 9),
                             end=self.moment(1, 12))
        first = Task.objects.create(user=self.user, title="Late", priority=1,
                                    estimate_minutes=120, due_at=self.moment(1, 20))
        blocked = Task.objects.create(user=self.user, title="After", estimate_minutes=30)
        blocked.depends_on.add(first)
        for number in range(12):
            Task.objects.create(user=self.user, title=f"T{number}", estimate_minutes=60)
        plan = suggest_day(self.user, day)
        blocks = plan["blocks"]
        self.assertEqual(blocks[0]["task"], first)
        self.assertNotIn(blocked, [b["task"] for b in blocks])
        for one, two in zip(blocks, blocks[1:]):
            self.assertLess(one["end"], two["start"])  # always a break between
        for b in blocks:
            self.assertFalse(b["start"] < self.moment(1, 12) and b["end"] > self.moment(1, 9))
            self.assertGreaterEqual(timezone.localtime(b["start"]).hour, 7)
        minutes = sum((b["end"] - b["start"]).seconds // 60 for b in blocks)
        self.assertLessEqual(minutes, 420)
        self.assertFalse(Task.objects.exclude(scheduled_start=None).exists())

    def test_overlap_is_found(self):
        for hour, minute in ((10, 0), (10, 30), (11, 0)):
            Event.objects.create(user=self.user, title="x", start=self.moment(0, hour, minute),
                                 end=self.moment(0, hour + 1, minute))
        rows = events_between(self.user, self.today, self.today)
        self.assertEqual(len(conflicts(rows)), 2)


class Assistant(Base):
    def ask(self, text):
        self.client.post("/assistant/ask/", {"text": text})
        return Proposal.objects.first()

    def test_the_four_examples(self):
        from apps.academics.models import Assignment, Exam
        course = self.course()
        Exam.objects.create(user=self.user, course=course, kind="midterm", title="Midterm",
                            starts_at=self.moment(9, 10))
        Assignment.objects.create(user=self.user, course=course, title="Shell lab",
                                  due_at=self.moment(3))
        Task.objects.create(user=self.user, title="Read", estimate_minutes=50)
        result = by_rules(self.user, "Schedule two hours of CSE316 study tomorrow.")
        length = sum((timezone.datetime.fromisoformat(a["end"])
                      - timezone.datetime.fromisoformat(a["start"])).seconds
                     for a in result["actions"])
        self.assertEqual(length, 7200)
        self.assertIn("CSE316", result["actions"][0]["title"])
        result = by_rules(self.user, "Create a seven-day preparation plan for my midterm.")
        self.assertGreaterEqual(len(result["actions"]), 5)
        result = by_rules(self.user, "Show me my incomplete assignments.")
        self.assertIn("Shell lab", result["rows"][0])
        self.assertFalse(result["actions"])
        result = by_rules(self.user, "Plan my week around my university classes.")
        self.assertTrue(result["actions"])

    def test_nothing_changes_before_the_student_agrees(self):
        self.course()
        proposal = self.ask("Schedule two hours of CSE316 study tomorrow")
        self.assertEqual(Event.objects.count(), 0)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(f"/assistant/{proposal.pk}/", {"chosen": [0]})
                         .status_code, 404)
        self.client.force_login(self.user)
        for _ in range(2):  # pressing twice adds it once
            self.client.post(f"/assistant/{proposal.pk}/", {"chosen": [0]})
        self.assertEqual(Event.objects.count(), 1)

    def test_changed_proposal_cannot_touch_other_students(self):
        theirs = Task.objects.create(user=self.other, title="Theirs")
        proposal = Proposal.objects.create(user=self.user, command="x", actions=[{
            "do": "plan", "task": theirs.pk, "title": "x", "start": self.moment(1).isoformat(),
            "end": self.moment(1, 13).isoformat()}])
        self.client.post(f"/assistant/{proposal.pk}/", {"chosen": [0]})
        theirs.refresh_from_db()
        self.assertIsNone(theirs.scheduled_start)

    @override_settings(AI_API_KEY="test", AI_MODEL="test", AI_BASE_URL="https://ai.example/v1")
    def test_ai_is_used_only_with_consent_and_never_gets_private_records(self):
        from apps.finance.models import Transaction
        from apps.personal.models import JournalEntry, Note
        JournalEntry.objects.create(user=self.user, day=self.today, diary="SECRET-DIARY")
        Note.objects.create(user=self.user, title="SECRET-NOTE", body="SECRET-NOTE")
        Transaction.objects.create(user=self.user, amount=5, day=self.today, note="SECRET-MONEY")
        reply = mock.Mock(status_code=200, ok=True)
        reply.json.return_value = {"choices": [{"message": {"content": json.dumps({
            "text": "Here", "actions": [{"do": "task", "title": "From AI"},
                                        {"do": "drop", "title": "bad"}]})}}]}
        with mock.patch("apps.assistant.services.requests.post", return_value=reply) as post:
            self.ask("Plan my day")
            post.assert_not_called()
            self.user.preferences.ai_enabled = True
            self.user.preferences.save()
            proposal = self.ask("Plan my day")
            post.assert_called_once()
            self.assertNotIn("SECRET", str(post.call_args))
            self.assertNotIn(self.user.email, str(post.call_args))
        self.assertEqual([a["title"] for a in proposal.actions], ["From AI"])
        self.assertEqual(Task.objects.count(), 0)

    def test_dates_in_words(self):
        for text, days in (("today", 0), ("tomorrow", 1), ("in 3 days", 3),
                           ("day after tomorrow", 2)):
            due = read_task(self.user, f"Call home {text} 6pm")["due"]
            self.assertEqual(timezone.localtime(timezone.datetime.fromisoformat(due)),
                             self.moment(days, 18), text)
