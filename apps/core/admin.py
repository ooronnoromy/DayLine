"""Admin for every table. Private writing and secrets are not shown to site staff."""
from django.apps import apps
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.accounts.models import Preferences, User

from .registry import MODULES

HIDDEN = {"personal.JournalEntry", "core.Version", "notify.PushDevice"}
SECRET = {"journal_lock", "calendar_key"}


@admin.register(User)
class DaylineUserAdmin(UserAdmin):
    ordering = ["email"]
    list_display = ["email", "first_name", "is_active", "is_staff", "date_joined"]
    search_fields = ["email", "first_name", "last_name"]
    fieldsets = [(None, {"fields": ["email", "password"]}),
                 ("Person", {"fields": ["first_name", "last_name"]}),
                 ("Access", {"fields": ["is_active", "is_staff", "is_superuser", "groups",
                                        "user_permissions"]}),
                 ("Dates", {"fields": ["last_login", "date_joined"]})]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "password1", "password2"]})]


@admin.register(Preferences)
class PreferencesAdmin(admin.ModelAdmin):
    exclude = list(SECRET)
    list_display = ["user", "timezone", "currency", "language"]


def register_all():
    search = {m.model_name: m.search for m in MODULES}
    for config in apps.get_app_configs():
        if not config.name.startswith("apps."):
            continue
        for model in config.get_models():
            label = model._meta.label
            if label in HIDDEN or model in (User, Preferences):
                continue
            names = {f.name for f in model._meta.concrete_fields}
            options = {"list_display": ["__str__"] + [n for n in ("user", "created_at")
                                                      if n in names],
                       "raw_id_fields": [f.name for f in model._meta.concrete_fields
                                         if f.is_relation],
                       "search_fields": list(search.get(label, ()))}
            admin.site.register(model, type(f"{model.__name__}Admin", (admin.ModelAdmin,), options))


register_all()
