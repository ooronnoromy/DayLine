"""Habits, goals, notes, journal, money, wellness, scores and reminders."""
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import override_settings

from apps.finance.models import Budget, Debt, Recurring, Transaction
from apps.finance.services import budgets
from apps.insights.services import daily_scores, summary
from apps.notify.models import Notification, PushDevice
from apps.notify.services import is_push_service, run
from apps.personal.models import Goal, Habit, HabitLog, JournalEntry, Note
from apps.personal.services import goal_progress, habit_stats
from apps.planner.models import Task
from apps.study.models import FocusSession
from apps.wellness.models import WellnessLog

from .base import PASSWORD, Base, timedelta, timezone


class Habits(Base):
    def test_daily_streak(self):
        habit = Habit.objects.create(user=self.user, name="Read")
        for back in (1, 2, 3, 6, 7):
            HabitLog.objects.create(user=self.user, habit=habit, amount=1,
                                    day=self.today - timedelta(back))
        self.assertEqual(habit_stats(habit, self.today)["streak"], 3)
        self.client.post(f"/habits/{habit.pk}/log/")
        habit = Habit.objects.get()
        self.assertEqual(habit_stats(habit, self.today)["streak"], 4)
        self.client.post(f"/habits/{habit.pk}/log/")  # a second press takes it back
        self.assertFalse(habit_stats(Habit.objects.get(), self.today)["done_today"])

    def test_habit_to_avoid_counts_only_when_recorded(self):
        habit = Habit.objects.create(user=self.user, name="No sugar", kind="avoid")
        self.assertFalse(habit_stats(habit, self.today)["done_today"])
        HabitLog.objects.create(user=self.user, habit=habit, amount=0, day=self.today)
        self.assertTrue(habit_stats(Habit.objects.get(), self.today)["done_today"])

    def test_goal_follows_linked_tasks(self):
        goal = Goal.objects.create(user=self.user, title="Ship it")
        for status in ("done", "planned"):
            goal.tasks.add(Task.objects.create(user=self.user, title=status, status=status))
        result = goal_progress(goal, self.today)
        self.assertEqual(result if isinstance(result, int) else result["percent"], 50)


class Notes(Base):
    def test_autosave_never_overwrites_a_newer_version(self):
        note = Note.objects.create(user=self.user, title="A", body="first")

        def save(body, stamp, **extra):
            return self.client.post(f"/notes/{note.pk}/save/", {
                "title": "A", "body": body, "stamp": stamp, **extra},
                content_type="application/json")
        old = note.updated_at.isoformat()
        new = save("from the laptop", old).json()["stamp"]
        self.assertEqual(save("from the phone", old).status_code, 409)
        note.refresh_from_db()
        self.assertEqual(note.body, "from the laptop")
        self.assertEqual(save("from the phone", old, force=True).status_code, 200)
        page = self.client.get(f"/notes/{note.pk}/")
        self.assertIn("from the laptop", [v.body for v in page.context["versions"]])
        self.assertNotEqual(old, new)

    def test_page_cannot_be_inside_itself(self):
        top = Note.objects.create(user=self.user, title="Top")
        inner = Note.objects.create(user=self.user, title="Inner", parent=top)
        self.client.post(f"/edit/notes/{top.pk}/", {"title": "Top", "parent": inner.pk})
        top.refresh_from_db()
        self.assertIsNone(top.parent)

    def test_flashcards_from_a_note(self):
        note = Note.objects.create(user=self.user, title="OS", body=(
            "- **Deadlock**: processes wait forever\nQ: What is paging?\nA: Fixed size blocks"))
        self.client.post(f"/notes/{note.pk}/cards/")
        from apps.study.models import Flashcard
        self.assertEqual(Flashcard.objects.count(), 2)


class Journal(Base):
    def test_write_and_lock(self):
        self.client.post("/journal/", {"diary": "A quiet day", "mood": 4})
        self.assertEqual(JournalEntry.objects.get().mood, 4)
        self.client.post("/settings/journal-lock/", {"new": "leaf-77", "password": PASSWORD})
        self.assertNotContains(self.client.get("/journal/"), "A quiet day")
        self.assertEqual(self.client.get("/settings/backup.json").status_code, 302)
        self.assertNotContains(self.client.get("/search/?q=quiet"), "A quiet day")
        for _ in range(5):
            self.client.post("/journal/door/", {"code": "wrong"})
        self.client.post("/journal/door/", {"code": "leaf-77"})
        self.assertNotContains(self.client.get("/journal/"), "A quiet day")  # blocked now
        from django.core.cache import cache
        cache.clear()
        self.client.post("/journal/door/", {"code": "leaf-77"})
        self.assertContains(self.client.get("/journal/"), "A quiet day")

    def test_lock_needs_the_account_password(self):
        self.client.post("/settings/journal-lock/", {"new": "leaf-77", "password": "wrong"})
        self.user.preferences.refresh_from_db()
        self.assertEqual(self.user.preferences.journal_lock, "")


class Money(Base):
    def test_amounts_stay_exact(self):
        for _ in range(3):
            self.client.post("/new/transactions/", {"kind": "expense", "amount": "0.10",
                                                    "category": "Food", "day": self.today})
        first = self.today.replace(day=1)
        Budget.objects.create(user=self.user, category="Food", amount=Decimal("0.25"))
        row = budgets(self.user, first, self.today)[0]
        self.assertEqual((row["spent"], row["left"]), (Decimal("0.30"), Decimal("-0.05")))

    def test_no_negative_amounts(self):
        self.client.post("/new/transactions/", {"kind": "expense", "amount": "-5",
                                                "category": "Food", "day": self.today})
        self.assertEqual(Transaction.objects.count(), 0)

    def test_paying_a_bill(self):
        bill = Recurring.objects.create(user=self.user, name="Internet", amount=800,
                                        category="Internet", next_due=self.today)
        self.client.post(f"/finance/{bill.pk}/pay/")
        bill.refresh_from_db()
        self.assertGreater(bill.next_due, self.today + timedelta(27))
        self.assertEqual(Transaction.objects.get().amount, 800)

    def test_settling_a_loan(self):
        debt = Debt.objects.create(user=self.user, direction="lent", person="A", amount=500)
        self.client.post(f"/finance/{debt.pk}/settle/")
        debt.refresh_from_db()
        self.assertEqual(debt.left, 0)


class Numbers(Base):
    def test_no_records_no_score(self):
        scores = daily_scores(self.user, self.today, self.today)
        self.assertIsNone(scores[self.today]["score"])
        self.assertIsNone(summary(self.user, self.today, self.today)["average_score"])

    def test_score_uses_only_the_parts_that_exist(self):
        Task.objects.create(user=self.user, title="a", status="done", due_at=self.moment(),
                            completed_at=timezone.now())
        Task.objects.create(user=self.user, title="b", due_at=self.moment())
        self.assertEqual(self.score(), 50)
        FocusSession.objects.create(user=self.user, started_at=self.moment(0, 0),
                                    finished_at=self.moment(0, 2), seconds=7200)
        self.assertEqual(self.score(), round((20 + 35) * 100 / 75))

    def score(self):
        return daily_scores(self.user, self.today, self.today)[self.today]["score"]

    def test_water(self):
        for _ in range(3):
            self.client.post("/wellness/drink/")
        self.assertEqual(WellnessLog.objects.get().water_glasses, 3)


class Reminders(Base):
    def test_each_reminder_is_sent_once(self):
        now = timezone.now()
        Task.objects.create(user=self.user, title="Call", remind_at=now - timedelta(minutes=1))
        Task.objects.create(user=self.user, title="Old", remind_at=now - timedelta(hours=9))
        Task.objects.create(user=self.user, title="Done", status="done",
                            remind_at=now - timedelta(minutes=1))
        for _ in range(3):
            run(now)
        self.assertEqual([n.title for n in Notification.objects.all()], ["Call"])
        self.assertEqual(Notification.objects.get().user, self.user)

    @override_settings(EMAIL_CONFIGURED=True)
    def test_email_only_when_chosen(self):
        now = timezone.now()
        Task.objects.create(user=self.user, title="Call", remind_at=now)
        self.user.preferences.email_reminders = True
        self.user.preferences.save()
        run(now)
        self.assertEqual([m.to for m in mail.outbox], [[self.user.email]])

    def test_only_real_push_services(self):
        self.assertTrue(is_push_service("https://fcm.googleapis.com/fcm/send/x"))
        for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://evil.com/x",
                    "https://fcm.googleapis.com.evil.com/x", "https://fcm.googleapis.com:22/x"):
            self.assertFalse(is_push_service(bad), bad)

    @override_settings(VAPID_PRIVATE_KEY="key")
    def test_dead_devices_are_forgotten(self):
        from pywebpush import WebPushException
        PushDevice.objects.create(user=self.user, endpoint="https://fcm.googleapis.com/x",
                                  p256dh="a", auth="b")
        gone = WebPushException("gone", response=mock.Mock(status_code=410))
        Task.objects.create(user=self.user, title="Call", remind_at=timezone.now())
        with mock.patch("apps.notify.services.webpush", side_effect=gone):
            run()
        self.assertFalse(PushDevice.objects.exists())

    def test_push_contact_may_be_a_plain_email(self):
        from config.env import contact
        self.assertEqual(contact("me@example.com"), "mailto:me@example.com")
        for good in ("mailto:me@example.com", "https://dayline.example.com"):
            self.assertEqual(contact(good), good)

    @override_settings(VAPID_PRIVATE_KEY="key")
    def test_a_bad_push_setting_does_not_stop_reminders(self):
        from py_vapid import VapidException
        PushDevice.objects.create(user=self.user, endpoint="https://fcm.googleapis.com/x",
                                  p256dh="a", auth="b")
        for title in ("One", "Two"):
            Task.objects.create(user=self.user, title=title, remind_at=timezone.now())
        with mock.patch("apps.notify.services.webpush", side_effect=VapidException("bad")):
            run()
        self.assertEqual(Notification.objects.count(), 2)
