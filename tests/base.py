from datetime import date, datetime, time, timedelta
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.academics.models import Course, Semester
from apps.accounts.models import User

PASSWORD = "Sage-green-88"


def make_user(email="one@example.com"):
    from allauth.account.models import EmailAddress
    user = User.objects.create_user(email=email, password=PASSWORD, first_name="Test")
    EmailAddress.objects.create(user=user, email=email, verified=True, primary=True)
    user.preferences.onboarded = True
    user.preferences.save()
    return user


def fill(user):
    call_command("sample_data", email=user.email, stdout=StringIO())


class Base(TestCase):
    """One student who is signed in, and another whose records must stay private."""

    def setUp(self):
        cache.clear()
        self.user, self.other = make_user(), make_user("two@example.com")
        self.client.force_login(self.user)
        timezone.activate("Asia/Dhaka")
        self.addCleanup(timezone.deactivate)
        self.today = timezone.localdate()

    def moment(self, days=0, hour=12, minute=0):
        return timezone.make_aware(datetime.combine(self.today + timedelta(days),
                                                    time(hour, minute)))

    def course(self, user=None, code="CSE316", **extra):
        user = user or self.user
        semester = Semester.objects.create(user=user, name=f"Term {code}",
                                           start=self.today - timedelta(30),
                                           end=self.today + timedelta(60))
        return Course.objects.create(user=user, semester=semester, code=code,
                                     title="Operating Systems", credits=3, **extra)


__all__ = ["Base", "PASSWORD", "date", "fill", "make_user", "time", "timedelta", "timezone"]
