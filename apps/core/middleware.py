from zoneinfo import ZoneInfo

from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone

POLICY = "; ".join([
    "default-src 'self'", "script-src 'self' https://challenges.cloudflare.com",
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob: https:", "font-src 'self' data:",
    "connect-src 'self'", "frame-src https://challenges.cloudflare.com", "object-src 'none'",
    "base-uri 'self'", "form-action 'self' https://accounts.google.com",
    "frame-ancestors 'none'"])


class DaylineMiddleware:
    """Uses the student's own clock and sends the browser our content rules."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        timezone.deactivate()
        if user.is_authenticated:
            timezone.activate(ZoneInfo(user.preferences.timezone))
            if not user.preferences.onboarded and request.path == reverse("dashboard"):
                return HttpResponseRedirect(reverse("onboarding"))
        response = self.get_response(request)
        if not request.path.startswith("/admin/"):
            response.headers.setdefault("Content-Security-Policy", POLICY)
        if user.is_authenticated and not request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
