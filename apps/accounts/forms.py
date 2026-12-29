import logging

import requests
from allauth.account import forms as allauth_forms
from allauth.account.adapter import get_adapter
from allauth.core import context
from django import forms
from django.conf import settings

from apps.core.forms import TimeInput, style

from .models import Preferences, Profile, User

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class HumanCheck:
    """Cloudflare Turnstile. The answer is checked here on the server, not in the browser."""

    def clean(self):
        data = super().clean()
        if settings.TURNSTILE_SECRET_KEY and not self.errors:
            request = context.request
            answer = request.POST.get("cf-turnstile-response", "")
            try:
                ok = bool(answer) and requests.post(VERIFY_URL, timeout=10, data={
                    "secret": settings.TURNSTILE_SECRET_KEY, "response": answer,
                    "remoteip": get_adapter().get_client_ip(request)}).json().get("success")
            except (requests.RequestException, ValueError):
                logging.getLogger("dayline").warning("Turnstile could not be reached")
                ok = False
            if not ok:
                raise forms.ValidationError("Please complete the human check and try again.")
        return data


class LoginForm(HumanCheck, allauth_forms.LoginForm):
    pass


class SignupForm(HumanCheck, allauth_forms.SignupForm):
    first_name = forms.CharField(max_length=60, label="Your first name")
    field_order = ["first_name", "email", "password1", "password2"]

    def save(self, request):
        user = super().save(request)
        user.first_name = self.cleaned_data["first_name"]
        user.save(update_fields=["first_name"])
        return user


class PreferencesForm(forms.ModelForm):
    weekend = forms.TypedMultipleChoiceField(
        choices=Preferences.WEEKDAYS, coerce=int, required=False, label="Weekend days",
        widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Preferences
        fields = ["theme", "wallpaper", "font_scale", "reduced_motion", "language", "timezone",
                  "currency", "week_start", "weekend", "wake_time", "sleep_time",
                  "daily_study_minutes", "weekly_study_minutes", "min_attendance",
                  "daily_spending_limit", "push_reminders", "email_reminders", "ai_enabled",
                  "ai_share_notes"]
        widgets = {"wake_time": TimeInput(), "sleep_time": TimeInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self)

    def clean_weekend(self):
        return sorted(self.cleaned_data["weekend"])


class OnboardingForm(PreferencesForm):
    HABITS = ["Wake up early", "Study for three hours", "Solve a coding problem", "Exercise",
              "Read a book", "Drink water", "Sleep on time"]
    first_name = forms.CharField(max_length=60, label="What should Dayline call you?")
    university = forms.CharField(max_length=120, required=False)
    department = forms.CharField(max_length=120, required=False)
    habits = forms.MultipleChoiceField(
        choices=[(h, h) for h in HABITS], required=False, widget=forms.CheckboxSelectMultiple,
        label="Habits to start with")

    class Meta(PreferencesForm.Meta):
        fields = ["wake_time", "sleep_time", "week_start", "weekend", "daily_study_minutes"]

    field_order = ["first_name", "university", "department"]


class ProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60, required=False)
    field_order = ["first_name", "last_name"]

    class Meta:
        model = Profile
        fields = ["university", "department", "student_id", "github", "about"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.initial.update(first_name=user.first_name, last_name=user.last_name)
        style(self)

    def save(self, commit=True):
        profile = super().save(commit)
        User.objects.filter(pk=profile.user_id).update(
            first_name=self.cleaned_data["first_name"], last_name=self.cleaned_data["last_name"])
        return profile
