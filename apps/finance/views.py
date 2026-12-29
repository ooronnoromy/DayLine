from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.dates import parse_day, span, today
from apps.core.registry import BY_KEY
from apps.core.views import describe, finished

from .models import Debt, Recurring, SavingsGoal, Transaction
from .services import budgets, by_category, month_bounds, pay, total


@login_required
def finance(request):
    user = request.user
    month = parse_day(f"{request.GET.get('month', '')}-01", today().replace(day=1))
    first, last = month_bounds(month)
    income, expense = total(user, "income", first, last), total(user, "expense", first, last)
    rows = Transaction.objects.mine(user).filter(day__range=(first, last))
    daily = {}
    for item in rows:
        if item.kind == "expense":
            daily[item.day] = daily.get(item.day, Decimal(0)) + item.amount
    categories = by_category(user, first, last)
    limit = user.preferences.daily_spending_limit
    spent_today = total(user, "expense", today(), today())
    return render(request, "finance/finance.html", {
        "month": month, "previous": first - timedelta(days=1), "following": last + timedelta(days=1),
        "income": income, "expense": expense, "balance": income - expense,
        "budgets": budgets(user, first, last), "limit": limit, "spent_today": spent_today,
        "limit_left": limit is not None and limit - spent_today,
        "limit_percent": spent_today * 100 / limit if limit else 0,
        "categories": [{**c, "percent": c["total"] * 100 / expense} for c in categories],
        "chart": {"labels": [d.strftime("%d %b") for d in span(first, last)],
                  "values": [float(daily.get(d, 0)) for d in span(first, last)],
                  "name": "Spent", "unit": user.preferences.symbol},
        "module": BY_KEY["transactions"], "rows": describe(BY_KEY["transactions"], rows[:100]),
        "savings": [{"goal": s, "percent": s.saved * 100 / s.target, "left": s.target - s.saved}
                    for s in SavingsGoal.objects.mine(user)],
        "recurring": Recurring.objects.mine(user).filter(active=True), "today": today(),
        "debts": [d for d in Debt.objects.mine(user) if d.left > 0],
        "is_now": first <= today() <= last})


@login_required
@require_POST
def pay_recurring(request, pk):
    item = get_object_or_404(Recurring.objects.mine(request.user), pk=pk, active=True)
    pay(item, today())
    messages.success(request, f"{item.name} recorded."
                     + (f" Next on {item.next_due:%d %B}." if item.active else ""))
    return finished(request, reverse("finance"))


@login_required
@require_POST
def settle(request, pk):
    item = get_object_or_404(Debt.objects.mine(request.user), pk=pk)
    item.returned = item.amount
    item.save()
    messages.success(request, f"Settled with {item.person}.")
    return finished(request, reverse("finance"))
