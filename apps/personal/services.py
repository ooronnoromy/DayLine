from datetime import timedelta

from apps.core.dates import longest_streak, span, streak, week_of


def is_met(habit, amount):
    """Did this day count? For habits to avoid, the target is a limit."""
    if habit.kind == "avoid":
        return amount is not None and (amount == 0 or not (habit.target == 1) and
                                       amount <= habit.target)
    return amount is not None and amount >= habit.target


def habit_stats(habit, today, week_start=6):
    """An avoid habit is logged as 0 when it was avoided, so silence is never counted."""
    amounts = {log.day: log.amount for log in habit.logs.all() if not log.deleted_at}
    met = {day for day, amount in amounts.items() if is_met(habit, amount)}
    first, last = week_of(today, week_start)
    this_week = sum(first <= d <= last for d in met)
    created = min([habit.created_at.date(), *amounts], default=today)
    days = max(1, min(30, (today - created).days + 1))
    recent = sum(today - timedelta(days=days - 1) <= d <= today for d in met)
    expected = days if habit.frequency == "daily" else max(1, days * habit.times_per_week / 7)
    if habit.frequency == "daily":
        run, best = streak(met, today), longest_streak(met)
    else:  # weeks in a row that reached the number of days
        weeks = {}
        for day in met:
            start = week_of(day, week_start)[0]
            weeks[start] = weeks.get(start, 0) + 1
        good = {w.toordinal() // 7 for w, n in weeks.items() if n >= habit.times_per_week}
        cursor = first.toordinal() // 7
        run = best = 0
        if cursor not in good:
            cursor -= 1
        while cursor in good:
            run, cursor = run + 1, cursor - 1
        count, before = 0, None
        for week in sorted(good):
            count = count + 1 if before == week - 1 else 1
            best, before = max(best, count), week
    return {"habit": habit, "amounts": amounts, "met": met, "today": amounts.get(today),
            "done_today": today in met, "streak": run, "best": best, "this_week": this_week,
            "percent": min(100, round(recent * 100 / expected)),
            "unit": "day" if habit.frequency == "daily" else "week",
            "week": [{"day": d, "met": d in met, "amount": amounts.get(d), "future": d > today}
                     for d in span(first, last)]}


def goal_progress(goal, today, week_start=6):
    """Average of milestones, linked tasks and linked habits, or the number typed in."""
    if goal.done:
        return 100
    parts = []
    steps = [s.done for s in goal.steps.all() if not s.deleted_at]
    tasks = [t.status == "done" for t in goal.tasks.all()
             if not t.deleted_at and t.status != "cancelled"]
    habits = [habit_stats(h, today, week_start)["percent"] for h in goal.habits.all()
              if not h.deleted_at]
    for flags in (steps, tasks):
        if flags:
            parts.append(sum(flags) * 100 / len(flags))
    if habits:
        parts.append(sum(habits) / len(habits))
    return round(sum(parts) / len(parts)) if parts else goal.progress
