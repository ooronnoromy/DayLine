"""Date helpers. A 'day' is always a day on the student's own clock."""
from datetime import date, datetime, time, timedelta

from django.utils import timezone


def today():
    return timezone.localdate()


def at(day, clock):
    """This time on this day, on the student's clock."""
    return timezone.make_aware(datetime.combine(day, clock))


def day_bounds(first, last=None):
    return at(first, time.min), at((last or first) + timedelta(days=1), time.min)


def parse_day(text, default=None):
    try:
        day = date.fromisoformat(text or "")
        return day if 1970 <= day.year <= 2200 else default
    except ValueError:
        return default


def parse_moment(text):
    """An ISO date and time from the calendar, or None."""
    try:
        moment = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return timezone.make_aware(moment) if timezone.is_naive(moment) else moment


def span(first, last):
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def week_of(day, week_start):
    first = day - timedelta(days=(day.weekday() - week_start) % 7)
    return first, first + timedelta(days=6)


def streak(days, end):
    """Days in a row up to `end`. A day that is not over yet does not break it."""
    days = set(days)
    cursor = end if end in days else end - timedelta(days=1)
    length = 0
    while cursor in days:
        length += 1
        cursor -= timedelta(days=1)
    return length


def longest_streak(days):
    best = run = 0
    before = None
    for day in sorted(set(days)):
        run = run + 1 if before and day - before == timedelta(days=1) else 1
        best, before = max(best, run), day
    return best


def heat_cells(amounts, end, weeks=26, week_start=6):
    """Weeks of days for a heatmap. Each day has a level from 0 (none) to 4 (most)."""
    first = week_of(end, week_start)[0] - timedelta(weeks=weeks - 1)
    top = max([float(v) for d, v in amounts.items() if first <= d <= end] or [0])
    cells = []
    for number in range(weeks):
        week = []
        for offset in range(7):
            day = first + timedelta(days=number * 7 + offset)
            value = amounts.get(day, 0)
            level = 0 if not value or not top else min(4, 1 + int(float(value) / max(float(top), 4) * 3.99))
            week.append(None if day > end else {"day": day, "value": value, "level": level})
        cells.append(week)
    return cells
