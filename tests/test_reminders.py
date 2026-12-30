"""The Reminders page: it rings, rings again until it is closed, and repeats."""
import json
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import Client, override_settings

from apps.notify.models import Notification, PushDevice, Reminder
from apps.notify.services import run

from .base import Base, timedelta, timezone

HX = {"HTTP_HX_REQUEST": "true"}


@override_settings(VAPID_PRIVATE_KEY="key")
class PersonalReminders(Base):
    def setUp(self):
        super().setUp()
        PushDevice.objects.create(user=self.user, endpoint="https://fcm.googleapis.com/x",
                                  p256dh="a", auth="b")
        patch = mock.patch("apps.notify.services.webpush")
        self.webpush = patch.start()
        self.addCleanup(patch.stop)
        self.start = timezone.now().replace(second=0, microsecond=0)

    def make(self, **extra):
        return Reminder.objects.create(**{"user": self.user, "title": "Call the bank",
                                          "at": self.start, **extra})

    def after(self, **span):
        run(self.start + timedelta(**span))
        return self.webpush.call_count

    def payload(self):
        return json.loads(self.webpush.call_args.args[1])

    def test_waits_for_its_time(self):
        self.make(at=self.start + timedelta(minutes=10))
        self.assertEqual(self.after(minutes=9), 0)
        self.assertEqual(self.after(minutes=10), 1)

    def test_rings_every_five_minutes_until_closed(self):
        item = self.make()
        self.assertEqual(self.after(), 1)
        self.assertEqual(self.after(minutes=1), 1)
        self.assertEqual(self.after(minutes=5), 2)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertTrue(self.payload()["stay"])
        # The phone has no page open, so it sends neither a session nor a CSRF token.
        phone = Client(enforce_csrf_checks=True)
        self.assertEqual(phone.post(self.payload()["stop"]).status_code, 200)
        self.assertEqual(self.after(minutes=10), 2)
        item.refresh_from_db()
        self.assertIsNotNone(item.done_at)

    def test_gives_up_after_an_hour(self):
        item = self.make()
        self.after()
        calls = self.after(minutes=60)
        self.assertEqual(self.after(minutes=70), calls)
        item.refresh_from_db()
        self.assertTrue(item.missed)
        self.assertContains(self.client.get("/reminders/"), "Missed")

    def test_repeating_moves_to_the_next_day(self):
        item = self.make(repeat="daily")
        self.after()
        old_stop = self.payload()["stop"]
        self.client.post(f"/reminders/{item.pk}/done/")
        item.refresh_from_db()
        self.assertEqual(item.at, self.start + timedelta(days=1))
        self.assertIsNone(item.done_at)
        self.assertEqual(self.after(days=1), 2)
        # Closing yesterday's notification must not silence today's.
        self.client.post(old_stop)
        self.assertEqual(self.after(days=1, minutes=5), 3)

    def test_days_missed_while_the_server_was_off_ring_once(self):
        item = self.make(repeat="daily", at=self.start - timedelta(days=4))
        self.assertEqual(self.after(), 1)
        item.refresh_from_db()
        self.assertGreater(item.at, self.start)

    def test_forged_and_foreign_stops_are_refused(self):
        item = self.make()
        self.after()
        self.assertEqual(self.client.post("/reminders/stop/forged/").status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(f"/reminders/{item.pk}/done/").status_code, 404)
        item.refresh_from_db()
        self.assertIsNotNone(item.ringing_since)

    def test_deleted_reminders_are_silent(self):
        self.make().soft_delete()
        self.assertEqual(self.after(), 0)

    def test_new_time_starts_it_again_and_new_title_does_not(self):
        item = self.make()
        self.after()
        self.client.post(f"/reminders/{item.pk}/done/")
        url = f"/edit/reminders/{item.pk}/"
        same = timezone.localtime(item.at).strftime("%Y-%m-%dT%H:%M")
        reply = self.client.post(url, {"title": "Call again", "at": same, "repeat": ""}, **HX)
        self.assertEqual(reply.status_code, 204)
        item.refresh_from_db()
        self.assertIsNotNone(item.done_at)
        later = timezone.localtime(item.at + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(url, {"title": "Call again", "at": later, "repeat": ""}, **HX)
        item.refresh_from_db()
        self.assertIsNone(item.done_at)

    def test_a_time_in_the_past_is_refused(self):
        with self.assertRaises(ValidationError):
            Reminder(user=self.user, title="x", at=self.start - timedelta(hours=1)).full_clean()

    def test_page_shows_each_group(self):
        self.make(title="Ring me")
        self.after()
        self.make(title="Much later", at=self.start + timedelta(days=2))
        page = self.client.get("/reminders/")
        for text in ("Ringing now", "Ring me", "Coming up", "Much later"):
            self.assertContains(page, text)


class PhoneAlarms(Base):
    """The Android app rings by itself. It reads the times and reports what was closed."""

    def setUp(self):
        super().setUp()
        self.start = timezone.now().replace(second=0, microsecond=0) + timedelta(hours=1)
        self.item = Reminder.objects.create(user=self.user, title="Call", at=self.start)
        self.phone = Client(enforce_csrf_checks=True)  # no session, only the key

    def alarms(self):
        return self.client.get("/reminders/alarms/").json()

    def close(self, item, moment, key=None):
        return self.phone.post(f"/reminders/alarms/{item.pk}/close/",
                               {"at": int(moment.timestamp() * 1000)},
                               HTTP_X_ALARM_KEY=key or self.alarms()["key"])

    def test_key_works_without_a_session_and_shows_only_my_reminders(self):
        Reminder.objects.create(user=self.other, title="Secret", at=self.start)
        key = self.alarms()["key"]
        reply = self.phone.get("/reminders/alarms/", HTTP_X_ALARM_KEY=key).json()
        self.assertEqual([(a["id"], a["title"], a["at"]) for a in reply["alarms"]],
                         [(self.item.pk, "Call", int(self.start.timestamp() * 1000))])

    def test_no_key_a_wrong_key_and_an_old_password_are_refused(self):
        key = self.alarms()["key"]
        self.assertEqual(self.phone.get("/reminders/alarms/").status_code, 401)
        self.assertEqual(self.phone.get("/reminders/alarms/",
                                        HTTP_X_ALARM_KEY="wrong").status_code, 401)
        self.user.set_password("Another-pass-99")
        self.user.save()
        self.assertEqual(self.phone.get("/reminders/alarms/",
                                        HTTP_X_ALARM_KEY=key).status_code, 401)

    def test_closing_needs_the_key_and_the_owner(self):
        url = f"/reminders/alarms/{self.item.pk}/close/"
        self.assertEqual(self.client.post(url, {"at": 1}).status_code, 401)
        self.client.force_login(self.other)
        self.assertEqual(self.close(self.item, self.start).status_code, 404)

    def test_closing_a_single_one_finishes_it(self):
        self.assertEqual(self.close(self.item, self.start).status_code, 200)
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.done_at)
        self.assertEqual(self.alarms()["alarms"], [])

    def test_closing_an_old_time_does_not_finish_a_moved_one(self):
        self.close(self.item, self.start - timedelta(days=1))
        self.item.refresh_from_db()
        self.assertIsNone(self.item.done_at)

    def test_repeating_gives_two_weeks_of_alarms(self):
        Reminder.objects.filter(pk=self.item.pk).update(repeat="daily")
        times = [a["at"] for a in self.alarms()["alarms"]]
        self.assertEqual(len(times), 14)
        self.assertEqual(times[1] - times[0], 86400000)

    def test_closing_a_repeating_one_before_the_server_rings(self):
        Reminder.objects.filter(pk=self.item.pk).update(repeat="daily")
        self.close(self.item, self.start)
        self.item.refresh_from_db()
        self.assertEqual(self.item.at, self.start + timedelta(days=1))
        self.assertIsNone(self.item.done_at)

    def test_closing_a_repeating_one_that_rings_and_a_late_close(self):
        Reminder.objects.filter(pk=self.item.pk).update(repeat="daily")
        run(self.start)
        self.close(self.item, self.start)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.ringing_since)
        self.assertEqual(self.item.at, self.start + timedelta(days=1))
        run(self.start + timedelta(days=1))
        self.close(self.item, self.start)  # the phone was offline and reports yesterday's again
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.ringing_since)

    def test_the_app_can_be_downloaded_after_signing_in(self):
        for page in ("/settings/", "/reminders/"):
            self.assertContains(self.client.get(page), "/app/Dayline.apk")
        reply = self.client.get("/app/Dayline.apk")
        self.assertEqual(reply["Content-Type"], "application/vnd.android.package-archive")
        self.assertIn('filename="Dayline.apk"', reply["Content-Disposition"])
        self.assertTrue(b"".join(reply.streaming_content).startswith(b"PK"))
        self.client.logout()
        self.assertEqual(self.client.get("/app/Dayline.apk").status_code, 302)

    def test_bad_time_is_refused(self):
        key = self.alarms()["key"]
        for value in ("x", "", "9" * 30):
            reply = self.phone.post(f"/reminders/alarms/{self.item.pk}/close/", {"at": value},
                                    HTTP_X_ALARM_KEY=key)
            self.assertEqual(reply.status_code, 400)

    def test_the_app_does_not_ask_for_browser_notifications(self):
        self.assertContains(self.client.get("/reminders/"), "Turn on notifications")
        page = self.client.get("/reminders/", HTTP_USER_AGENT="Chrome DaylineApp/1.0")
        self.assertNotContains(page, "Turn on notifications")
        self.assertContains(page, "dayline://alarms")
