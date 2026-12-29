import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework.authtoken.models import Token

from apps.core import backup, navigation
from apps.core.models import Attachment
from apps.core.views import journal_is_locked
from apps.personal.models import Habit

from .forms import OnboardingForm, PreferencesForm, ProfileForm


@login_required
def onboarding(request):
    prefs = request.user.preferences
    form = OnboardingForm(request.POST or None, instance=prefs, initial={
        "first_name": request.user.first_name, "university": request.user.profile.university,
        "department": request.user.profile.department})
    if request.method == "POST" and form.is_valid():
        form.save()
        prefs.onboarded = True
        prefs.save()
        user, data = request.user, form.cleaned_data
        user.first_name = data["first_name"]
        user.save(update_fields=["first_name"])
        user.profile.university, user.profile.department = data["university"], data["department"]
        user.profile.save()
        have = set(Habit.objects.mine(user).values_list("name", flat=True))
        Habit.objects.bulk_create([Habit(user=user, name=h) for h in data["habits"]
                                   if h not in have])
        return redirect("dashboard")
    return render(request, "accounts/onboarding.html", {"form": form})


@login_required
def settings_page(request):
    prefs = request.user.preferences
    form = PreferencesForm(request.POST or None, instance=prefs)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Settings saved.")
            return redirect("settings")
        prefs.refresh_from_db()
    groups = [
        ("Look", ["theme", "wallpaper", "font_scale", "reduced_motion", "language"]),
        ("Time and money", ["timezone", "week_start", "weekend", "wake_time", "sleep_time",
                            "currency", "daily_spending_limit"]),
        ("Study", ["daily_study_minutes", "weekly_study_minutes", "min_attendance"]),
        ("Reminders", ["push_reminders", "email_reminders"]),
        ("Assistant", ["ai_enabled", "ai_share_notes"])]
    return render(request, "accounts/settings.html", {
        "form": form, "groups": [(t, [form[n] for n in names]) for t, names in groups],
        "nav_groups": navigation.build(prefs), "push_ready": bool(settings.VAPID_PRIVATE_KEY),
        "ai_ready": bool(settings.AI_API_KEY and settings.AI_MODEL),
        "feed": prefs.calendar_key and request.build_absolute_uri(
            reverse("calendar_feed", args=[prefs.calendar_key])),
        "token": request.session.pop("new_token", None),
        "has_token": Token.objects.filter(user=request.user).exists()})


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user.profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {
        "security": [
            ("account_change_password", "key-round", "Password", "Change it"),
            ("account_email", "mail", "Email", "Change or confirm your address"),
            ("mfa_index", "shield-check", "Two-step sign-in", "Use an authenticator app"),
            ("usersessions_list", "monitor-smartphone", "Devices", "See and sign out other devices")],
        "form": form, "logins": request.user.login_events.all()[:15]})


@login_required
@require_POST
def secret(request, what):
    """Make or remove the private calendar address and the API key."""
    prefs, make = request.user.preferences, request.POST.get("make") == "1"
    if what == "calendar":
        prefs.calendar_key = secrets.token_urlsafe(32) if make else ""
        prefs.save(update_fields=["calendar_key"])
    else:
        Token.objects.filter(user=request.user).delete()
        if make:
            request.session["new_token"] = Token.objects.create(user=request.user).key
    messages.success(request, "Done. The old one no longer works." if make else "Turned off.")
    return redirect(reverse("settings") + "#connections")


@login_required
@require_POST
def journal_lock(request):
    prefs, new = request.user.preferences, request.POST.get("new", "")
    if not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "Your account password is not right.")
    elif new and len(new) < 4:
        messages.error(request, "Use at least 4 characters for the journal lock.")
    else:
        prefs.journal_lock = make_password(new) if new else ""
        prefs.save(update_fields=["journal_lock"])
        request.session.pop("journal_open_until", None)
        messages.success(request, "Journal lock is on." if new else "Journal lock is off.")
    return redirect(reverse("settings") + "#data")


@login_required
def export_data(request):
    if journal_is_locked(request):
        messages.error(request, "The backup includes your journal. Unlock the journal first.")
        return redirect("journal")
    response = HttpResponse(backup.export(request.user), content_type="application/json")
    response["Content-Disposition"] = \
        f'attachment; filename="dayline-backup-{timezone.localdate()}.json"'
    return response


@login_required
@require_POST
def restore_data(request):
    upload = request.FILES.get("file")
    if not upload or upload.size > 30 * 1024 * 1024:
        messages.error(request, "Choose a Dayline backup file of up to 30 MB.")
    elif not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "Your account password is not right.")
    else:
        try:
            count = backup.restore(request.user, upload.read().decode("utf-8", "replace"))
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, f"{count} records restored.")
    return redirect(reverse("settings") + "#data")


@login_required
@require_POST
def delete_account(request):
    user = request.user
    if user.has_usable_password() and not user.check_password(request.POST.get("password", "")) \
            or request.POST.get("confirm") != "DELETE":
        messages.error(request, "Type your password and the word DELETE to delete the account.")
        return redirect(reverse("settings") + "#data")
    for item in Attachment.objects.of(user):
        item.file.delete(save=False)
    logout(request)
    user.delete()
    return redirect("account_login")
