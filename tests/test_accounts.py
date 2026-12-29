"""Signing up, signing in and the account's own settings."""
from unittest import mock

from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import LoginEvent, User
from apps.planner.models import Task

from .base import PASSWORD, Base


class SignUp(Base):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def sign_up(self, **extra):
        page = self.client.get("/accounts/signup/")
        fields = page.context["form"].fields if page.context and "form" in page.context else {}
        data = {name: PASSWORD for name in fields if "password" in name}
        return self.client.post("/accounts/signup/", {
            "email": "new@example.com", "first_name": "New", "name": "New", **data, **extra})

    def test_new_account_is_set_up(self):
        self.sign_up()
        user = User.objects.get(email="new@example.com")
        self.assertEqual(user.preferences.timezone, "Asia/Dhaka")
        self.assertEqual(user.preferences.currency, "BDT")
        self.assertEqual(user.preferences.weekend, [4, 5])

    def test_welcome_page_comes_first(self):
        self.sign_up()
        user = User.objects.get(email="new@example.com")
        self.client.force_login(user)
        self.assertRedirects(self.client.get("/"), "/welcome/")

    @override_settings(ALLOW_REGISTRATION=False)
    def test_private_mode(self):
        self.sign_up()
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    @override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret")
    def test_robot_check_happens_on_the_server(self):
        with mock.patch("apps.accounts.forms.requests.post") as post:
            post.return_value.json.return_value = {"success": False}
            self.sign_up(**{"cf-turnstile-response": "fake"})
            self.assertFalse(User.objects.filter(email="new@example.com").exists())
            post.return_value.json.return_value = {"success": True}
            self.sign_up(**{"cf-turnstile-response": "good"})
        self.assertTrue(User.objects.filter(email="new@example.com").exists())


class SignIn(Base):
    def test_history_and_wrong_password(self):
        self.client.logout()
        for word in ("wrong", PASSWORD):
            self.client.post("/accounts/login/", {"login": self.user.email, "password": word})
        states = list(LoginEvent.objects.filter(user=self.user).order_by("pk")
                      .values_list("success", flat=True))
        self.assertEqual(states[-2:], [False, True])

    def test_too_many_tries(self):
        self.client.logout()
        limits = {"login_failed": "3/m/ip,3/5m/key"}
        with override_settings(ACCOUNT_RATE_LIMITS=limits):
            for _ in range(5):
                self.client.post("/accounts/login/", {"login": self.user.email,
                                                      "password": "wrong"})
            self.client.post("/accounts/login/", {"login": self.user.email,
                                                  "password": PASSWORD})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_email(self):
        self.client.logout()
        self.client.post("/accounts/password/reset/", {"email": self.user.email})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/password/reset/key/", mail.outbox[0].body)

    def test_forms_need_the_security_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post("/tasks/quick/", {"text": "x"}).status_code, 403)
        self.assertEqual(strict.post("/api/v1/tasks/", {"title": "x"}).status_code, 403)
        self.assertEqual(Task.objects.count(), 0)

    def test_sign_out_other_devices(self):
        phone = Client()
        for one in (phone, self.client):
            one.post("/accounts/login/", {"login": self.user.email, "password": PASSWORD})
            one.get("/")
        self.assertEqual(phone.get("/").status_code, 200)
        self.client.post(reverse("usersessions_list"))
        self.assertEqual(phone.get("/").status_code, 302)


class Own(Base):
    def test_settings_save(self):
        form = self.client.get("/settings/").context["form"]
        from .test_records import form_values
        data = form_values(form) | {"theme": "dark", "language": "bn", "week_start": 0}
        self.assertEqual(self.client.post("/settings/", data).status_code, 302)
        page = self.client.get("/").content.decode()
        self.assertIn('data-theme="dark"', page)
        self.assertIn("ড্যাশবোর্ড", page)

    def test_menu_layout(self):
        self.client.post("/layout/", {"nav_hidden": ["finance"], "widget_hidden": ["quote"]},
                         content_type="application/json")
        page = self.client.get("/")
        links = {link["name"]: link["hidden"] for g in page.context["nav"] for link in g["links"]}
        self.assertTrue(links["finance"])
        self.assertEqual(self.client.post("/layout/", {"nav_order": "x"},
                                          content_type="application/json").status_code, 400)

    def test_delete_account(self):
        Task.objects.create(user=self.user, title="Mine")
        self.client.post("/settings/delete/", {"password": PASSWORD, "confirm": "no"})
        self.client.post("/settings/delete/", {"password": "wrong", "confirm": "DELETE"})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.client.post("/settings/delete/", {"password": PASSWORD, "confirm": "DELETE"})
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Task.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.other.pk).exists())
