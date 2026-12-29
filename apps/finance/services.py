import calendar
from datetime import timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.db.models import Sum

from .models import Budget, Transaction

STEPS = {"weekly": timedelta(weeks=1), "monthly": relativedelta(months=1),
         "semester": relativedelta(months=4), "yearly": relativedelta(years=1)}


def month_bounds(day):
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def total(user, kind, first, last):
    return Transaction.objects.mine(user).filter(kind=kind, day__range=(first, last)).aggregate(
        t=Sum("amount"))["t"] or Decimal(0)


def by_category(user, first, last):
    return list(Transaction.objects.mine(user).filter(kind="expense", day__range=(first, last))
                .order_by().values("category").annotate(total=Sum("amount")).order_by("-total"))


def budgets(user, first, last):
    spent = {row["category"]: row["total"] for row in by_category(user, first, last)}
    spent[""] = sum(spent.values(), Decimal(0))
    return [{"budget": b, "spent": spent.get(b.category, Decimal(0)),
             "left": b.amount - spent.get(b.category, Decimal(0)),
             "percent": spent.get(b.category, Decimal(0)) * 100 / b.amount}
            for b in Budget.objects.mine(user)]


@transaction.atomic
def pay(recurring, day):
    """Record the payment and move the due date on by one period."""
    Transaction.objects.create(
        user=recurring.user, recurring=recurring, amount=recurring.amount, day=day,
        kind="income" if recurring.kind == "income" else "expense",
        category=recurring.category, note=recurring.name)
    if recurring.every == "once":
        recurring.active = False
    else:
        recurring.next_due += STEPS[recurring.every]
    recurring.save()
