from allauth.account.adapter import get_adapter
from django.core.exceptions import PermissionDenied
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import LoginEvent, Preferences, Profile, User


@receiver(post_save, sender=User)
def add_settings(instance, created, **_kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)
        # Friday and Saturday, the usual weekend in Bangladesh. Changeable in Settings.
        Preferences.objects.get_or_create(user=instance, defaults={"weekend": [4, 5]})


def address(request):
    try:
        return get_adapter().get_client_ip(request)
    except PermissionDenied:  # no address, such as a sign-in made by a command
        return None


def remember(user, request, success):
    if request is not None:
        LoginEvent.objects.create(user=user, success=success,
                                  ip=address(request),
                                  device=request.META.get("HTTP_USER_AGENT", "")[:200])


@receiver(user_logged_in)
def logged_in(user, request, **_kwargs):
    remember(user, request, True)


@receiver(user_login_failed)
def login_failed(credentials, request=None, **_kwargs):
    email = credentials.get("email") or credentials.get("username") or ""
    user = User.objects.filter(email__iexact=email).first()
    if user:
        remember(user, request, False)


@receiver(user_logged_out)
def logged_out(user, request, **_kwargs):
    if user and request is not None and getattr(request, "session", None):
        user.push_devices.filter(session_key=request.session.session_key).delete()
