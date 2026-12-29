from . import navigation


def shell(request):
    """What the frame around every page needs."""
    from django.conf import settings
    user = getattr(request, "user", None)
    base = {"GOOGLE_LOGIN": settings.GOOGLE_LOGIN,
            "ALLOW_REGISTRATION": settings.ALLOW_REGISTRATION,
            "EMAIL_CONFIGURED": settings.EMAIL_CONFIGURED,
            "TURNSTILE_SITE_KEY": settings.TURNSTILE_SITE_KEY}
    if not user or not user.is_authenticated or request.headers.get("HX-Request"):
        return {**base, "prefs": getattr(user, "preferences", None)
                if user and user.is_authenticated else None}
    prefs = user.preferences
    return {**base, "prefs": prefs, "nav": navigation.build(prefs),
            "unread": user.notifications.filter(read_at=None).count()}
