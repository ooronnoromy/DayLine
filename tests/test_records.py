"""Every record type: forms, archive, undo, search, export, API and privacy."""
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token

from apps.core import backup
from apps.core.models import Attachment, Owned
from apps.core.registry import BACKUP_ORDER, BY_KEY, MODULES
from apps.personal.models import JournalEntry, Note
from apps.planner.models import Task

from .base import Base, fill

HX = {"HTTP_HX_REQUEST": "true"}


def form_values(form):
    """What a browser would send back for a form that was opened and not changed."""
    data = {}
    for field in form:
        value = field.value()
        if value is None or value is False:
            continue
        if hasattr(field.field.widget, "format_value") and not isinstance(value, (list, tuple)):
            value = field.field.widget.format_value(value)
            if isinstance(value, list):
                value = value[0] if value else ""
        elif isinstance(value, (list, tuple)):
            value = [getattr(v, "pk", v) for v in value]
        data[field.name] = "" if value is None else value
    return data


class EveryModule(Base):
    def setUp(self):
        super().setUp()
        fill(self.user)
        fill(self.other)

    def examples(self):
        for module in MODULES:
            obj = module.model.objects.mine(self.user).first()
            if obj and module.key != "journal":
                yield module, obj

    def test_sample_data_covers_most_types(self):
        self.assertGreater(len(list(self.examples())), 30)

    def test_edit_form_saves_what_it_shows(self):
        for module, obj in self.examples():
            with self.subTest(module.key):
                url = reverse("edit", args=[module.key, obj.pk])
                form = self.client.get(url, **HX).context["form"]
                reply = self.client.post(url, form_values(form), **HX)
                self.assertEqual(reply.status_code, 204, getattr(
                    reply, "context", None) and reply.context["form"].errors)

    def test_new_form_makes_a_record(self):
        for module, obj in self.examples():
            with self.subTest(module.key):
                form = self.client.get(reverse("edit", args=[module.key, obj.pk]),
                                       **HX).context["form"]
                data = form_values(form)
                for name in ("name", "title"):
                    if name in data:
                        data[name] = "A brand new one"
                for name in ("day", "letter", "category", "measure", "person"):
                    if name in data and module.key in (
                            "attendance", "habit-logs", "wellness", "bands", "budgets",
                            "wellness-goals"):
                        data[name] = {"day": "2020-02-02", "letter": "X", "category": "Books",
                                      "measure": "steps"}[name]
                if module.key == "sessions":
                    data["finished_at"] = data.get("finished_at") or data["started_at"]
                before = module.model.objects.of(self.user).count()
                reply = self.client.post(reverse("new", args=[module.key]), data, **HX)
                self.assertEqual(reply.status_code, 204, getattr(
                    reply, "context", None) and reply.context["form"].errors)
                self.assertGreater(module.model.objects.of(self.user).count(), before)

    def test_archive_delete_undo_and_erase(self):
        for module, obj in list(self.examples()):
            if not module.model.objects.mine(self.user).filter(pk=obj.pk).exists():
                continue
            with self.subTest(module.key):
                def do(action):
                    return self.client.post(reverse("act", args=[module.key, obj.pk, action]))

                def visible():
                    return module.model.objects.mine(self.user).filter(pk=obj.pk).exists()
                do("archive")
                self.assertFalse(visible())
                do("restore")
                self.assertTrue(visible())
                self.assertEqual(do("erase").status_code, 400)
                do("delete")
                self.assertFalse(visible())
                do("restore")
                self.assertTrue(visible())

    def test_erase_really_deletes(self):
        task = Task.objects.mine(self.user).first()
        for action in ("delete", "erase"):
            self.client.post(reverse("act", args=["tasks", task.pk, action]))
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    def test_another_student_gets_nothing(self):
        for module in MODULES:
            theirs = module.model.objects.mine(self.other).first()
            if not theirs:
                continue
            with self.subTest(module.key):
                urls = [reverse("edit", args=[module.key, theirs.pk])] * (module.key != "journal")
                if module.object_page:
                    urls.append(reverse(module.object_page, args=[theirs.pk]))
                if module.key != "journal":
                    urls.append(f"/api/v1/{module.key}/{theirs.pk}/")
                for url in urls:
                    self.assertEqual(self.client.get(url).status_code, 404, url)
                for action in ("delete", "archive", "restore", "erase", "toggle"):
                    reply = self.client.post(reverse("act", args=[module.key, theirs.pk, action]))
                    self.assertEqual(reply.status_code, 404)
                theirs.refresh_from_db()
                self.assertIsNone(theirs.deleted_at)

    def test_forms_and_api_refuse_links_to_other_students(self):
        for module, obj in self.examples():
            for field in module.model._meta.concrete_fields:
                if field.name not in module.fields or not field.many_to_one \
                        or not issubclass(field.related_model, Owned):
                    continue
                theirs = field.related_model.objects.mine(self.other).first() \
                    or field.related_model.objects.create(user=self.other)
                with self.subTest(module=module.key, field=field.name):
                    url = reverse("edit", args=[module.key, obj.pk])
                    data = form_values(self.client.get(url, **HX).context["form"])
                    reply = self.client.post(url, {**data, field.name: theirs.pk}, **HX)
                    self.assertEqual(reply.status_code, 422)
                    reply = self.client.patch(f"/api/v1/{module.key}/{obj.pk}/",
                                              {field.name: theirs.pk},
                                              content_type="application/json")
                    self.assertEqual(reply.status_code, 400)

    def test_every_action_url_checks_the_owner(self):
        from apps.academics.models import ClassSlot, Course
        from apps.finance.models import Debt, Recurring
        from apps.notify.models import Reminder
        from apps.personal.models import Habit
        from apps.planner.models import Event
        pairs = {"complete": Task, "add_subtask": Task, "log_habit": Habit, "pay": Recurring,
                 "settle": Debt, "set_grade": Course, "cancel_class": ClassSlot, "skip": Event,
                 "save_note": Note, "note_cards": Note,
                 "reminder_done": Reminder}
        for name, model in pairs.items():
            with self.subTest(name):
                theirs = model.objects.mine(self.other).first()
                reply = self.client.post(reverse(name, args=[theirs.pk]),
                                         {"title": "x", "day": self.today})
                self.assertEqual(reply.status_code, 404)

    def test_lists_search_and_csv_show_only_my_records(self):
        Note.objects.create(user=self.other, title="Their secret page")
        for url in ("/notes/", "/search/?q=secret", "/list/notes/export.csv", "/archive/"):
            self.assertNotIn("Their secret page",
                             self.client.get(url, follow=True).content.decode())

    def test_backup_goes_into_another_account(self):
        text = backup.export(self.user)
        counts = {k: BY_KEY[k].model.objects.of(self.user).count() for k in BACKUP_ORDER}
        backup.restore(self.other, text)
        for key, count in counts.items():
            self.assertEqual(BY_KEY[key].model.objects.of(self.other).count(), count, key)
            self.assertEqual(BY_KEY[key].model.objects.of(self.user).count(), count, key)
        task = Task.objects.of(self.other).get(title="Revise CPU scheduling")
        self.assertEqual(task.course.user, self.other)
        self.assertEqual(task.subtasks.count(), 2)

    def test_broken_backup_changes_nothing(self):
        before = Task.objects.of(self.user).count()
        data = json.loads(backup.export(self.user))
        data["records"]["courses"][0]["credits"] = "many"
        for text in ("not json", "{}", json.dumps(data)):
            with self.assertRaises(Exception):
                backup.restore(self.user, text)
        self.assertEqual(Task.objects.of(self.user).count(), before)


class Rules(Base):
    def test_csv_cells_cannot_become_formulas(self):
        Task.objects.create(user=self.user, title="=HYPERLINK(1)")
        text = self.client.get("/list/tasks/export.csv").content.decode()
        self.assertIn("'=HYPERLINK(1)", text)

    def test_dangerous_text_is_shown_as_text(self):
        note = Note.objects.create(user=self.user, title="<script>alert(1)</script>", body=(
            "<img src=x onerror=alert(1)> <script>alert(2)</script> [a](javascript:alert(3))"))
        page = self.client.get(f"/notes/{note.pk}/").content.decode()
        preview = page.split('id="preview"')[1].split("</form>")[0]
        self.assertNotIn("<script", preview)
        self.assertNotIn("onerror", preview)
        self.assertNotIn("javascript:", preview)
        self.assertNotIn("<script>alert(1)", page)

    def test_pages_send_a_strict_content_policy(self):
        policy = self.client.get("/")["Content-Security-Policy"]
        self.assertIn("script-src 'self'", policy)
        self.assertNotIn("unsafe-eval", policy)
        self.assertNotIn("unsafe-inline", policy.split("script-src")[1].split(";")[0])

    def test_return_address_cannot_leave_the_site(self):
        reply = self.client.post("/new/tags/", {"name": "a", "next": "https://evil.example/"})
        self.assertNotIn("evil", reply["Location"])

    def test_same_tag_twice_is_an_error_message(self):
        self.client.post("/new/tags/", {"name": "exam"})
        reply = self.client.post("/new/tags/", {"name": "exam"}, **HX)
        self.assertEqual(reply.status_code, 422)

    def test_attachments(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            task = Task.objects.create(user=self.user, title="With files")
            url = reverse("attach", args=["tasks", task.pk])
            for name in ("page.html", "picture.svg", "run.exe"):
                self.client.post(url, {"file": SimpleUploadedFile(name, b"x")})
            self.assertEqual(Attachment.objects.count(), 0)
            self.client.post(url, {"file": SimpleUploadedFile("notes.pdf", b"%PDF-1.4")})
            item = Attachment.objects.get()
            link = reverse("file", args=[item.pk])
            self.assertEqual(b"".join(self.client.get(link).streaming_content), b"%PDF-1.4")
            self.client.force_login(self.other)
            self.assertEqual(self.client.get(link).status_code, 404)
            self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_api_needs_a_key_and_hides_the_journal(self):
        JournalEntry.objects.create(user=self.user, day=self.today, diary="private")
        self.client.logout()
        self.assertIn(self.client.get("/api/v1/tasks/").status_code, (401, 403))
        key = {"HTTP_AUTHORIZATION": f"Token {Token.objects.create(user=self.user).key}"}
        self.assertEqual(self.client.get("/api/v1/journal/", **key).status_code, 404)
        made = self.client.post("/api/v1/tasks/", {"title": "From a phone"}, **key)
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual(Task.objects.get().user, self.user)
        self.assertEqual(self.client.get("/api/v1/tasks/", **key).json()["count"], 1)
        self.client.delete(f"/api/v1/tasks/{made.json()['id']}/", **key)
        self.assertIsNotNone(Task.objects.get().deleted_at)

    def test_signed_out_visitors_see_no_page(self):
        self.client.logout()
        for name in ("dashboard", "my_day", "tasks", "university", "notes", "finance",
                     "journal", "settings", "analytics", "assistant", "export_data"):
            self.assertIn("/accounts/login/", self.client.get(reverse(name))["Location"])


class Pages(Base):
    PAGES = ["/", "/?arrange=1", "/my-day/", "/my-day/?view=list", "/my-day/?view=agenda",
             "/my-day/?view=month", "/week/", "/calendar/", "/tasks/", "/tasks/?view=board",
             "/tasks/?view=matrix", "/tasks/?view=today", "/tasks/?view=upcoming",
             "/tasks/?view=overdue", "/tasks/?view=calendar", "/university/", "/routine/",
             "/exams/", "/cgpa/", "/cgpa/?target=3.8&ahead=60", "/study/", "/coding/",
             "/roadmaps/", "/snippets/", "/focus/", "/flashcards/", "/flashcards/review/",
             "/habits/", "/goals/", "/notes/", "/journal/", "/finance/", "/wellness/",
             "/analytics/", "/analytics/?range=year", "/reports/", "/reports/?kind=month",
             "/reports/?format=csv", "/assistant/", "/reminders/", "/notifications/", "/settings/", "/profile/",
             "/archive/", "/archive/?show=deleted", "/search/?q=cse", "/welcome/", "/offline/",
             "/sw.js", "/manifest.webmanifest", "/healthz", "/accounts/email/",
             "/accounts/password/change/", "/accounts/sessions/", "/accounts/2fa/"]

    def check(self):
        for url in self.PAGES + [f"/list/{m.key}/" for m in MODULES if not m.parent]:
            with self.subTest(url):
                self.assertEqual(self.client.get(url, follow=True).status_code, 200)

    def test_new_account(self):
        self.check()

    def test_account_with_records(self):
        fill(self.user)
        self.check()

    def test_strange_addresses_do_not_crash(self):
        for url in ("/my-day/?day=nonsense", "/finance/?month=99", "/cgpa/?target=x&ahead=-1",
                    "/analytics/?range=custom&from=z&to=q", "/journal/?day=2099-01-01&month=x",
                    "/tasks/?status=zz&priority=q&sort=1&page=x", "/list/courses/?page=999",
                    "/reports/?day=0", "/routine/?day=1", "/wellness/?day=x", "/?arrange=9",
                    "/university/?semester=x", "/focus/?task=x"):
            with self.subTest(url):
                self.assertEqual(self.client.get(url, follow=True).status_code, 200)
