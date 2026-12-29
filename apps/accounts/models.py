from datetime import time
from zoneinfo import available_timezones

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("An email address is needed.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **extra)


class User(AbstractUser):
    username = None
    email = models.EmailField("email address", unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    def __str__(self):
        return self.email

    @property
    def short_name(self):
        return self.first_name or self.email.split("@")[0].title()


class Profile(models.Model):
    user = models.OneToOneField(User, models.CASCADE, related_name="profile")
    university = models.CharField(max_length=120, blank=True)
    department = models.CharField(max_length=120, blank=True)
    student_id = models.CharField("student ID", max_length=40, blank=True)
    about = models.TextField(blank=True, max_length=500)
    github = models.URLField("GitHub link", blank=True)


def check_timezone(name):
    if name not in available_timezones():
        raise ValidationError("Choose a time zone such as Asia/Dhaka.")


class Preferences(models.Model):
    class Theme(models.TextChoices):
        AUTO = "auto", "Same as my device"
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"

    class Wallpaper(models.TextChoices):
        PLAIN = "plain", "Plain"
        PAPER = "paper", "Ruled paper"
        GRID = "grid", "Graph paper"
        LEAVES = "leaves", "Leaves"

    WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"),
                (4, "Friday"), (5, "Saturday"), (6, "Sunday")]

    user = models.OneToOneField(User, models.CASCADE, related_name="preferences")
    theme = models.CharField(max_length=5, choices=Theme.choices, default=Theme.AUTO)
    wallpaper = models.CharField(max_length=6, choices=Wallpaper.choices,
                                 default=Wallpaper.PLAIN)
    font_scale = models.PositiveSmallIntegerField("text size", default=100, choices=[
        (90, "Small"), (100, "Normal"), (112, "Large"), (125, "Very large")])
    reduced_motion = models.BooleanField("reduce motion", default=False)
    language = models.CharField(max_length=2, default="en",
                                choices=[("en", "English"), ("bn", "বাংলা (menus only)")])
    timezone = models.CharField("time zone", max_length=60, default="Asia/Dhaka",
                                validators=[check_timezone])
    currency = models.CharField(max_length=3, default="BDT", choices=[
        ("BDT", "৳ Bangladeshi Taka"), ("USD", "$ US Dollar"), ("EUR", "€ Euro"),
        ("INR", "₹ Indian Rupee"), ("GBP", "£ British Pound")])
    week_start = models.PositiveSmallIntegerField("week starts on", choices=WEEKDAYS, default=6)
    weekend = models.JSONField(default=list, blank=True)
    wake_time = models.TimeField("wake up at", default=time(7))
    sleep_time = models.TimeField("go to sleep at", default=time(23))
    daily_study_minutes = models.PositiveSmallIntegerField(
        "daily study target (minutes)", default=120, validators=[MaxValueValidator(1440)])
    weekly_study_minutes = models.PositiveSmallIntegerField(
        "weekly study target (minutes)", default=720, validators=[MaxValueValidator(10080)])
    min_attendance = models.PositiveSmallIntegerField(
        "minimum attendance (%)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="From your university's rules. You can set a different one for a course.")
    daily_spending_limit = models.DecimalField(max_digits=12, decimal_places=2, null=True,
                                               blank=True, validators=[MinValueValidator(0)])
    push_reminders = models.BooleanField("browser notifications", default=True)
    email_reminders = models.BooleanField(default=False)
    ai_enabled = models.BooleanField("use the AI provider in the assistant", default=False)
    ai_share_notes = models.BooleanField(
        "allow the AI provider to read a note when I ask for flashcards", default=False)
    nav_order = models.JSONField(default=list, blank=True)
    nav_hidden = models.JSONField(default=list, blank=True)
    widget_order = models.JSONField(default=list, blank=True)
    widget_hidden = models.JSONField(default=list, blank=True)
    sidebar_small = models.BooleanField(default=False)
    onboarded = models.BooleanField(default=False)
    calendar_key = models.CharField(max_length=64, blank=True, db_index=True)
    journal_lock = models.CharField(max_length=200, blank=True)  # a password hash

    @property
    def symbol(self):
        return {"BDT": "৳", "USD": "$", "EUR": "€", "INR": "₹", "GBP": "£"}[self.currency]


class LoginEvent(models.Model):
    BROWSERS = [("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"), ("Safari/", "Safari")]
    SYSTEMS = [("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
               ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux")]

    user = models.ForeignKey(User, models.CASCADE, related_name="login_events")
    success = models.BooleanField(default=True)
    ip = models.GenericIPAddressField(null=True)
    device = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    @property
    def short_device(self):
        def first(pairs):
            return next((name for sign, name in pairs if sign in self.device), "")
        return " on ".join(filter(None, (first(self.BROWSERS), first(self.SYSTEMS)))) or "Unknown"
