from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import Owned

CATEGORIES = [(name, name) for name in (
    "Food", "Transport", "University", "Books", "Internet", "Shopping",
    "Software subscriptions", "Entertainment", "Personal expenses", "Income", "Other")]


def money(label=None, **extra):
    extra.setdefault("validators", [MinValueValidator(Decimal("0.01"))])
    return models.DecimalField(label, max_digits=12, decimal_places=2, **extra)


class Recurring(Owned):
    """Subscriptions, tuition and other payments that come back."""

    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, default="subscription", choices=[
        ("subscription", "Subscription"), ("tuition", "Tuition or semester fee"),
        ("income", "Regular income"), ("other", "Other payment")])
    amount = money()
    category = models.CharField(max_length=30, choices=CATEGORIES, default="Other")
    every = models.CharField("repeats", max_length=8, default="monthly", choices=[
        ("once", "Only once"), ("weekly", "Every week"), ("monthly", "Every month"),
        ("semester", "Every 4 months"), ("yearly", "Every year")])
    next_due = models.DateField()
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-active", "next_due"]

    def __str__(self):
        return self.name


class Transaction(Owned):
    kind = models.CharField(max_length=7, default="expense", choices=[
        ("expense", "Expense"), ("income", "Income")])
    amount = money()
    category = models.CharField(max_length=30, choices=CATEGORIES, default="Food")
    day = models.DateField("date")
    note = models.CharField(max_length=200, blank=True)
    recurring = models.ForeignKey(Recurring, models.SET_NULL, null=True, blank=True,
                                  editable=False)

    class Meta:
        ordering = ["-day", "-id"]
        indexes = [models.Index(fields=["user", "day"])]

    def __str__(self):
        return self.note or self.category


class Budget(Owned):
    category = models.CharField(max_length=30, choices=[("", "Everything")] + CATEGORIES,
                                blank=True)
    amount = money("monthly limit")

    class Meta:
        ordering = ["category"]
        constraints = [models.UniqueConstraint(
            fields=["user", "category"], condition=models.Q(deleted_at=None),
            name="budget_once")]

    def __str__(self):
        return self.category or "Everything"


class SavingsGoal(Owned):
    name = models.CharField(max_length=120)
    target = money()
    saved = money(default=Decimal(0), validators=[MinValueValidator(0)])
    target_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Debt(Owned):
    direction = models.CharField(max_length=8, choices=[
        ("lent", "I lent money"), ("borrowed", "I borrowed money")])
    person = models.CharField(max_length=120)
    amount = money()
    returned = money("paid back", default=Decimal(0), validators=[MinValueValidator(0)])
    due = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["due"]

    @property
    def left(self):
        return self.amount - self.returned

    def __str__(self):
        return self.person
