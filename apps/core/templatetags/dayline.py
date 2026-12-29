import re
from functools import lru_cache
from pathlib import Path

import markdown as md
import nh3
from django import template
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

register = template.Library()


@lru_cache(maxsize=None)
def _icon(name):
    text = (Path(settings.BASE_DIR) / "frontend" / "icons" / f"{name}.svg").read_text("utf-8")
    return text[text.index("<svg"):].split(">", 1)[1].rsplit("</svg>", 1)[0].strip()


@register.simple_tag
def icon(name, size=20):
    """A Lucide line icon, drawn in the text colour."""
    return format_html(
        '<svg width="{0}" height="{0}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
        'class="shrink-0">{1}</svg>', size, mark_safe(_icon(name)))


@register.filter
def duration(minutes):
    hours, rest = divmod(int(minutes or 0), 60)
    if hours and rest:
        return f"{hours}h {rest}m"
    return f"{hours}h" if hours else f"{rest}m"


@register.simple_tag(takes_context=True)
def money(context, value):
    prefs = context.get("prefs")
    value = value or 0
    return f"{'−' if value < 0 else ''}{prefs.symbol if prefs else '৳'}{abs(value):,.2f}"


@register.filter
def device(user_agent):
    """The browser and system in words, such as Chrome on Android."""
    from apps.accounts.models import LoginEvent
    return LoginEvent(device=user_agent).short_device


@register.filter
def countdown(moment):
    if not moment:
        return ""
    today = timezone.localdate()
    day = timezone.localtime(moment).date() if hasattr(moment, "hour") else moment
    days = (day - today).days
    if hasattr(moment, "hour") and moment < timezone.now():
        return "overdue" if days == 0 else f"{-days} day{'s' * (days != -1)} late"
    if days < 0:
        return f"{-days} day{'s' * (days != -1)} late"
    return {0: "today", 1: "tomorrow"}.get(days, f"in {days} days")


@register.filter
def get(mapping, key):
    return mapping.get(key)


@register.filter
def times(value, other):
    return float(value or 0) * float(other)


TAGS = {"p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "ul", "ol", "li", "strong", "em", "del",
        "blockquote", "code", "pre", "a", "img", "table", "thead", "tbody", "tr", "th", "td",
        "input", "span", "div"}


def render_markdown(text):
    """Markdown to HTML. Everything unsafe is stripped, whatever was typed."""
    kept = []

    def keep(match):  # Markdown must not touch the inside of $formulas$
        kept.append(match[0])
        return f"xMATHx{len(kept) - 1}xENDx"

    text = re.sub(r"\$\$.+?\$\$|\$[^\s$](?:[^$\n]*[^\s$])?\$", keep, text or "", flags=re.S)
    html = md.markdown(text, extensions=["fenced_code", "tables", "sane_lists", "nl2br"])
    html = re.sub(r"<li>\s*(?:<p>)?\[( |x|X)\]\s*", lambda m: (
        '<li class="check"><input type="checkbox" disabled'
        + (" checked> " if m[1] != " " else "> ")), html)
    html = nh3.clean(
        html, tags=TAGS, url_schemes={"http", "https", "mailto"}, link_rel="noopener noreferrer",
        attributes={"a": {"href", "title"}, "img": {"src", "alt", "title"},
                    "code": {"class"}, "li": {"class"}, "th": {"style"}, "td": {"style"},
                    "input": {"type", "checked", "disabled"}},
        filter_style_properties={"text-align"})
    return mark_safe(re.sub(r"xMATHx(\d+)xENDx", lambda m: escape(kept[int(m[1])])
                            if int(m[1]) < len(kept) else "", html))


@register.filter
def markdown(text):
    return render_markdown(text)


@register.simple_tag(takes_context=True)
def query(context, **changes):
    """The current address with some of its parameters changed."""
    params = context["request"].GET.copy()
    for name, value in changes.items():
        if value in (None, ""):
            params.pop(name, None)
        else:
            params[name] = value
    return "?" + params.urlencode()


@register.inclusion_tag("parts/bar.html")
def bar(percent, label=""):
    percent = max(0, min(100, float(percent or 0)))
    return {"percent": round(percent, 1), "label": label}


@register.inclusion_tag("parts/heatmap.html")
def heatmap(cells, unit="", label="Activity"):
    return {"weeks": cells, "unit": unit, "label": label}


@register.inclusion_tag("parts/menu.html")
def record_menu(key, obj, **extra):
    """Edit, archive and delete for one record."""
    return {"key": key, "obj": obj, **extra}


@register.inclusion_tag("parts/add.html")
def add_button(key, text, look="btn-quiet", **start):
    from urllib.parse import urlencode
    start = {k: getattr(v, "pk", v) for k, v in start.items() if v not in (None, "")}
    return {"url": reverse("new", args=[key]) + ("?" + urlencode(start) if start else ""),
            "text": text, "look": look}


@register.inclusion_tag("parts/empty.html")
def empty(icon, title, text=""):
    return {"icon": icon, "title": title, "text": text}


@register.inclusion_tag("parts/files.html")
def files(key, obj):
    from apps.core.views import attachments
    return {"key": key, "obj": obj, "files": attachments(obj)}


@register.filter
def link(obj):
    from apps.core.registry import for_object
    return for_object(obj).link(obj)
