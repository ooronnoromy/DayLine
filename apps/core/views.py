import csv
import json
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import BooleanField, ProtectedError, Q
from django.http import (FileResponse, Http404, HttpResponse, HttpResponseBadRequest,
                         JsonResponse)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from .actions import record, save_form
from .forms import form_for
from .models import Attachment
from .registry import BY_KEY, MODULES

SAFE_FILES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".txt", ".md", ".csv", ".doc",
              ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".zip", ".py", ".ipynb"}
SHOWN_IN_PAGE = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".gif": "image/gif", ".webp": "image/webp", ".pdf": "application/pdf"}


def journal_is_locked(request):
    return bool(request.user.preferences.journal_lock) and \
        request.session.get("journal_open_until", 0) < timezone.now().timestamp()


def module_or_404(key):
    if key not in BY_KEY:
        raise Http404
    return BY_KEY[key]


def own(request, module, pk, everything=False):
    rows = module.model.objects
    rows = rows.of(request.user) if everything else rows.mine(request.user)
    return get_object_or_404(rows, pk=pk)


def is_hx(request):
    return request.headers.get("HX-Request") == "true"


def back(request, fallback):
    """Return to the page the student was on, never to another website."""
    target = request.POST.get("next") or request.headers.get("Referer", "")
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return fallback


def finished(request, fallback):
    if is_hx(request):
        response = HttpResponse(status=204)
        response["HX-Redirect" if request.POST.get("go") else "HX-Refresh"] = \
            fallback if request.POST.get("go") else "true"
        return response
    return redirect(back(request, fallback))


# ---------- lists ----------

def filtered(request, module, rows):
    """Apply the search box and filters. Returns rows and what the filter bar shows."""
    words = request.GET.get("q", "").strip()[:100]
    if words and module.search:
        match = Q()
        for name in module.search:
            match |= Q(**{f"{name}__icontains": words})
        rows = rows.filter(match)
    bar = []
    for name in module.filters:
        item = module.model._meta.get_field(name)
        if item.is_relation:
            options = [(str(o.pk), str(o)) for o in item.related_model.objects.mine(request.user)]
        elif item.choices:
            options = [(str(v), t) for v, t in item.choices if str(v)]
        elif isinstance(item, BooleanField):
            options = [("1", "Yes"), ("0", "No")]
        else:
            values = module.model.objects.mine(request.user).order_by().exclude(**{name: ""})
            options = [(v, v) for v in values.values_list(name, flat=True).distinct()]
        chosen = request.GET.get(name, "")
        if chosen in dict(options):
            rows = rows.filter(**{name: chosen})
        else:
            chosen = ""
        if options:
            bar.append({"name": name, "label": str(item.verbose_name).capitalize(),
                        "options": options, "chosen": chosen})
    return rows, {"q": words, "bar": bar, "searchable": bool(module.search),
                  "active": bool(words or any(f["chosen"] for f in bar))}


def describe(module, rows):
    return [{"obj": o, "link": module.link(o), "detail": module.detail(o), "side": module.side(o),
             "on": getattr(o, module.toggle) if module.toggle else None} for o in rows]


@login_required
def list_view(request, key):
    module = module_or_404(key)
    if module.parent:
        raise Http404
    rows = module.model.objects.mine(request.user)
    if module.related:
        rows = rows.select_related(*module.related)
    rows, filters = filtered(request, module, rows)
    page = Paginator(rows.distinct(), 40).get_page(request.GET.get("page"))
    return render(request, "core/list.html", {
        "module": module, "page": page, "now": timezone.now(), "rows": describe(module, page), "filters": filters})


@login_required
def edit(request, key, pk=None):
    module = module_or_404(key)
    if key == "journal":
        return redirect("journal")
    obj = own(request, module, pk, everything=True) if pk else None
    start = {} if pk else {n: v for n, v in request.GET.items() if n in module.fields}
    if key == "events" and not pk and "start" not in start:  # the next full hour
        hour = timezone.localtime().replace(minute=0, second=0, microsecond=0)
        start |= {"start": hour + timedelta(hours=1), "end": hour + timedelta(hours=2)}
    form = form_for(module)(request.POST or None, instance=obj, user=request.user,
                            initial=start)
    if request.method == "POST" and form.is_valid():
        new = obj is None
        try:
            with transaction.atomic():
                saved = save_form(form)
        except IntegrityError:
            form.add_error(None, "You already have one like this.")
        else:
            messages.success(request, f"{module.one.capitalize()} {'added' if new else 'saved'}.")
            if new and module.object_page and not module.parent:
                target = module.link(saved)
                if is_hx(request):
                    return HttpResponse(status=204, headers={"HX-Redirect": target})
                return redirect(target)
            return finished(request, module.url if not module.parent else reverse("dashboard"))
    # Long forms show what matters first and fold the rest away.
    names = list(form.fields)
    split = 6 if len(names) > 8 else len(names)
    later = [form[n] for n in names[split:]]
    return render(request, "core/dialog.html" if is_hx(request) else "core/form.html", {
        "form": form, "first": [form[n] for n in names[:split]], "later": later,
        "open_later": any(f.errors for f in later) or any(n in start for n in names[split:]),
        "module": module, "obj": obj,
        "next": request.POST.get("next") or back(request, module.url if not module.parent
                                                 else reverse("dashboard"))},
        status=422 if form.errors else 200)


# ---------- quick actions ----------

@login_required
@require_POST
def act(request, key, pk, action):
    module = module_or_404(key)
    if key == "journal" and journal_is_locked(request):
        raise Http404
    obj = own(request, module, pk, everything=True)
    if action == "delete":
        obj.soft_delete()
        record(obj, "Deleted")
        messages.success(request, format_html(
            '{} deleted. <button class="link" data-post="{}">Undo</button>',
            module.one.capitalize(), reverse("act", args=[key, pk, "restore"])))
        gone = back(request, "").split("?")[0]
        if module.object_page and gone.endswith(reverse(module.object_page, args=[pk])):
            return redirect(module.url)
    elif action == "restore":
        obj.deleted_at, obj.archived = None, False
        try:
            with transaction.atomic():
                obj.save()
        except IntegrityError:
            messages.error(request, "It cannot come back, because a newer one replaced it.")
        else:
            record(obj, "Restored")
            messages.success(request, f"{module.one.capitalize()} restored.")
    elif action == "archive":
        obj.archived = True
        obj.save(update_fields=["archived", "updated_at"])
        record(obj, "Archived")
        messages.success(request, format_html(
            '{} archived. <button class="link" data-post="{}">Undo</button>',
            module.one.capitalize(), reverse("act", args=[key, pk, "restore"])))
    elif action == "erase":
        if not obj.deleted_at:
            return HttpResponseBadRequest("Delete it first.")
        for attachment in Attachment.objects.of(request.user).filter(
                content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk):
            attachment.file.delete(save=False)
            attachment.delete()
        try:
            obj.delete()
        except ProtectedError:
            return HttpResponseBadRequest("Something still uses this.")
        messages.success(request, "Erased for good.")
    elif action == "toggle" and module.toggle:
        setattr(obj, module.toggle, not getattr(obj, module.toggle))
        if hasattr(obj, "completed_at"):
            obj.completed_at = timezone.now() if getattr(obj, module.toggle) else None
        obj.save()
        if key == "subtasks":  # a task with a checklist shows how much of it is done
            states = [x.done for x in obj.task.subtasks.all() if not x.deleted_at]
            if not obj.task.closed:
                type(obj.task).objects.filter(pk=obj.task_id).update(
                    progress=sum(states) * 100 // len(states))
    elif action in ("favourite", "pinned") and hasattr(obj, action):
        type(obj).objects.filter(pk=obj.pk).update(**{action: not getattr(obj, action)})
    else:
        raise Http404
    return finished(request, module.url)


@login_required
@require_GET
def export_csv(request, key):
    module = module_or_404(key)
    if key == "journal":
        raise Http404
    rows, _ = filtered(request, module, module.model.objects.mine(request.user))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="dayline-{key}.csv"'
    response.write("\ufeff")  # so Excel shows Bangla text correctly
    writer = csv.writer(response)
    writer.writerow(module.fields)
    many = {f.name for f in module.model._meta.many_to_many}
    for obj in rows.distinct():
        line = []
        for name in module.fields:
            value = getattr(obj, name)
            value = ", ".join(str(o) for o in value.all()) if name in many else \
                "" if value is None else str(value)
            # A cell starting like a formula could run in a spreadsheet.
            line.append("'" + value if value[:1] in "=+@\t\r" or
                        value[:1] == "-" and not value[1:2].isdigit() else value)
        writer.writerow(line)
    return response


# ---------- search, archive, attachments ----------

def find(user, words, limit=6):
    groups = []
    for module in MODULES:
        if not module.search:
            continue
        match = Q()
        for name in module.search:
            match |= Q(**{f"{name}__icontains": words})
        rows = list(module.model.objects.mine(user).filter(match)[:limit])
        if rows:
            groups.append({"module": module, "rows": describe(module, rows)})
    return groups


@login_required
def search(request):
    words = request.GET.get("q", "").strip()[:100]
    groups = find(request.user, words) if len(words) > 1 else []
    if is_hx(request):
        return render(request, "core/results.html", {"groups": groups, "words": words})
    return render(request, "core/search.html", {"groups": groups, "words": words})


@login_required
def archive(request):
    shown = request.GET.get("show", "archived")
    groups = []
    for module in MODULES:
        rows = module.model.objects.of(request.user)
        rows = rows.exclude(deleted_at=None) if shown == "deleted" else \
            rows.filter(archived=True, deleted_at=None)
        rows = list(rows.order_by("-updated_at")[:50])
        if rows and module.key != "journal":
            groups.append({"module": module, "rows": describe(module, rows)})
    return render(request, "core/archive.html", {"groups": groups, "shown": shown})


@login_required
@require_POST
def attach(request, key, pk):
    module = module_or_404(key)
    obj = own(request, module, pk)
    upload = request.FILES.get("file")
    suffix = Path(upload.name).suffix.lower() if upload else ""
    if not upload:
        messages.error(request, "Choose a file first.")
    elif suffix not in SAFE_FILES:
        messages.error(request, f"{suffix or 'That'} files cannot be attached.")
    elif upload.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        messages.error(request, f"Files can be up to {settings.MAX_UPLOAD_MB} MB.")
    else:
        Attachment.objects.create(user=request.user, target=obj, file=upload,
                                  name=Path(upload.name).name[:200], size=upload.size)
        messages.success(request, "File attached.")
    return redirect(back(request, module.link(obj)))


def attachments(obj):
    return Attachment.objects.mine(obj.user).filter(
        content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)


@login_required
@require_GET
def download(request, pk):
    item = get_object_or_404(Attachment.objects.mine(request.user), pk=pk)
    suffix = Path(item.name).suffix.lower()
    try:
        opened = item.file.open("rb")
    except FileNotFoundError:
        raise Http404
    response = FileResponse(opened, as_attachment=suffix not in SHOWN_IN_PAGE,
                            filename=item.name,
                            content_type=SHOWN_IN_PAGE.get(suffix, "application/octet-stream"))
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def remove_attachment(request, pk):
    item = get_object_or_404(Attachment.objects.mine(request.user), pk=pk)
    item.file.delete(save=False)
    item.delete()
    messages.success(request, "File removed.")
    return redirect(back(request, reverse("dashboard")))


# ---------- layout ----------

@login_required
@require_POST
def save_layout(request):
    """Remember the order of dashboard widgets and sidebar links."""
    try:
        data = json.loads(request.body)
    except ValueError:
        return HttpResponseBadRequest()
    if not isinstance(data, dict):
        return HttpResponseBadRequest()
    prefs = request.user.preferences
    for name in ("nav_order", "nav_hidden", "widget_order", "widget_hidden"):
        value = data.get(name)
        if value is not None:
            if not isinstance(value, list) or len(value) > 100 \
                    or not all(isinstance(v, str) and len(v) < 60 for v in value):
                return HttpResponseBadRequest()
            setattr(prefs, name, value)
    if isinstance(data.get("sidebar_small"), bool):
        prefs.sidebar_small = data["sidebar_small"]
    prefs.save()
    return JsonResponse({"ok": True})


# ---------- installed app ----------

def health(_request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


@cache_control(no_cache=True)
def service_worker(_request):
    body = (settings.BASE_DIR / "static" / "js" / "sw.js").read_text("utf-8")
    from django.templatetags.static import static
    files = [static(p) for p in ("css/app.css", "js/app.js", "js/offline.js", "vendor/htmx.min.js",
                                 "icons/icon-192.png")]
    return HttpResponse(body.replace("__FILES__", json.dumps(files)),
                        content_type="text/javascript")


def manifest(_request):
    from django.templatetags.static import static
    return JsonResponse({
        "id": "/", "name": "Dayline", "short_name": "Dayline", "start_url": "/", "scope": "/",
        "description": "Plan your day, your studies and your projects.",
        "display": "standalone", "background_color": "#E5E8CE", "theme_color": "#E5E8CE",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static("icons/maskable-512.png"), "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"}],
        "shortcuts": [{"name": "Focus timer", "url": reverse("focus")},
                      {"name": "My day", "url": reverse("my_day")}],
    }, content_type="application/manifest+json")


def offline(request):
    return render(request, "core/offline.html")
