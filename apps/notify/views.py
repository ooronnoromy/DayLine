import json
from datetime import datetime, timezone as utc_zone
from functools import wraps
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode

from apps.accounts.models import User
from apps.core.views import finished

from .models import PushDevice, Reminder
from .services import (STOP_SALT, alarms, close_alarm, forget_device, is_push_service, push,
                       stop_ringing)

ALARM_SALT = "dayline.alarm.key"


def public_key():
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    if not settings.VAPID_PRIVATE_KEY:
        return ""
    return b64urlencode(Vapid02.from_string(settings.VAPID_PRIVATE_KEY).public_key.public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint))


@login_required
def reminders(request):
    rows = Reminder.objects.mine(request.user)
    waiting = rows.filter(done_at=None, missed=False)
    return render(request, "notify/reminders.html", {
        "ringing": waiting.exclude(ringing_since=None),
        "coming": waiting.filter(ringing_since=None),
        "past": rows.exclude(done_at=None, missed=False).order_by("-at")[:30],
        "has_device": request.user.push_devices.exists(),
        "in_app": "DaylineApp" in request.headers.get("User-Agent", "")})


@login_required
@require_POST
def reminder_done(request, pk):
    item = get_object_or_404(Reminder.objects.mine(request.user), pk=pk)
    if item.ringing_since or not item.repeat:
        stop_ringing(item, timezone.now())
    return finished(request, reverse("reminders"))


@csrf_exempt  # sent by the phone without a page. The signed address is the permission.
@require_POST
def reminder_stop(request, token):
    try:
        pk, since = signing.loads(token, salt=STOP_SALT, max_age=86400)
    except signing.BadSignature:
        return HttpResponseBadRequest()
    item = Reminder.objects.filter(pk=pk, ringing_since=parse_datetime(since)).first()
    if item:
        stop_ringing(item, timezone.now())
    return JsonResponse({"ok": True})


@login_required
@require_GET
def android_app(_request):
    """The Android app. Its file is replaced for every new version, see the README."""
    try:
        file = open(settings.BASE_DIR / "downloads" / "Dayline.apk", "rb")
    except FileNotFoundError:
        raise Http404
    return FileResponse(file, as_attachment=True, filename="Dayline.apk",
                        content_type="application/vnd.android.package-archive")


def alarm_user(request):
    """Who the Android app's key belongs to. A new password makes old keys useless."""
    try:
        pk, proof = signing.loads(request.headers.get("X-Alarm-Key", ""), salt=ALARM_SALT,
                                  max_age=86400 * 365)
    except signing.BadSignature:
        return None
    user = User.objects.filter(pk=pk, is_active=True).select_related("preferences").first()
    return user if user and constant_time_compare(proof, user.get_session_auth_hash()) else None


def on_own_clock(view):
    """Run the view for the key's owner, with days counted in their time zone."""
    @wraps(view)
    def inner(request, *args, **kwargs):
        user = alarm_user(request)
        if not user and request.method == "GET" and request.user.is_authenticated:
            user = request.user  # the app's first visit, with the page's own session
        if not user:
            return JsonResponse({"error": "Sign in again."}, status=401)
        with timezone.override(ZoneInfo(user.preferences.timezone)):
            return view(request, user, *args, **kwargs)
    return inner


@require_GET
@on_own_clock
def alarm_list(request, user):
    """The coming alarms, and a key so that the app can ask again without a page."""
    now = timezone.now()
    return JsonResponse({
        "now": int(now.timestamp() * 1000),
        "key": signing.dumps([user.pk, user.get_session_auth_hash()], salt=ALARM_SALT),
        "alarms": [{"id": item.pk, "title": item.title, "note": item.note,
                    "at": int(moment.timestamp() * 1000)}
                   for item, moment in alarms(user, now)]},
        headers={"Cache-Control": "no-store"})


@csrf_exempt  # only the key is accepted here, never the session
@require_POST
@on_own_clock
def alarm_close(request, user, pk):
    item = get_object_or_404(Reminder.objects.mine(user).select_related("user__preferences"),
                             pk=pk)
    try:
        moment = datetime.fromtimestamp(int(request.POST.get("at", "")) / 1000, utc_zone.utc)
    except (ValueError, OverflowError, OSError):
        return HttpResponseBadRequest()
    close_alarm(item, moment, timezone.now())
    return JsonResponse({"ok": True})


@login_required
def notifications(request):
    return render(request, "notify/notifications.html", {
        "rows": request.user.notifications.all()[:100]})


@login_required
@require_POST
def read(request, pk=None):
    rows = request.user.notifications.filter(read_at=None)
    if pk:
        item = get_object_or_404(request.user.notifications, pk=pk)
        rows.filter(pk=pk).update(read_at=timezone.now())
        safe = url_has_allowed_host_and_scheme(item.url, {request.get_host()})
        return redirect(item.url if safe else reverse("notifications"))
    rows.update(read_at=timezone.now())
    return redirect("notifications")


@login_required
def device(request):
    """This browser's push address: the public key, saving it, removing it."""
    if request.method == "GET":
        return JsonResponse({"key": public_key()})
    if request.method == "DELETE":
        forget_device(request)
        return JsonResponse({"ok": True})
    try:
        data = json.loads(request.body)
        item = PushDevice(user=request.user, endpoint=data["endpoint"],
                          p256dh=data["keys"]["p256dh"], auth=data["keys"]["auth"],
                          session_key=request.session.session_key)
        item.clean_fields()
    except (ValueError, KeyError, TypeError, ValidationError):
        return HttpResponseBadRequest()
    if not is_push_service(item.endpoint):
        return HttpResponseBadRequest("Unknown push service")
    PushDevice.objects.update_or_create(endpoint=item.endpoint, defaults={
        "user": request.user, "p256dh": item.p256dh, "auth": item.auth,
        "session_key": item.session_key})
    return JsonResponse({"ok": True})


@login_required
@require_POST
def test(request):
    count = push(request.user, "Dayline works", "Reminders will look like this.", "/")
    messages.success(request, "Sent. It should arrive in a moment.") if count else messages.error(
        request, "Nothing was sent. Turn on notifications on this device first.")
    return redirect(reverse("settings") + "#reminders")
