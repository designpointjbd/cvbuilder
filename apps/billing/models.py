from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class SubscriptionPlan(models.Model):
    class Interval(models.TextChoices):
        MONTH = "month", "Monthly"
        YEAR = "year", "Annual"

    slug = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=240, blank=True)
    amount_minor = models.PositiveIntegerField(
        default=0,
        help_text="Price in the currency's minor unit (for example, euro cents).",
    )
    currency = models.CharField(
        max_length=3,
        choices=(("eur", "EUR"), ("usd", "USD"), ("gbp", "GBP")),
        default="eur",
    )
    interval = models.CharField(max_length=8, choices=Interval.choices)
    is_active = models.BooleanField(
        default=False,
        help_text="Enable checkout only after setting the amount and Stripe credentials.",
    )
    is_featured = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("amount_minor", "interval")
        verbose_name = "subscription plan"
        verbose_name_plural = "subscription plans"

    def __str__(self) -> str:
        return self.name

    @property
    def display_price(self) -> str:
        amount = Decimal(self.amount_minor) / Decimal(100)
        return f"{self.currency.upper()} {amount:,.2f}"

    def clean(self) -> None:
        if self.is_active and self.amount_minor <= 0:
            raise ValidationError({"amount_minor": "Active plans must have a price greater than zero."})


class Subscription(models.Model):
    class Status(models.TextChoices):
        INCOMPLETE = "incomplete", "Incomplete"
        ACTIVE = "active", "Active"
        TRIALING = "trialing", "Trialing"
        PAST_DUE = "past_due", "Past due"
        CANCELED = "canceled", "Canceled"
        UNPAID = "unpaid", "Unpaid"
        PAUSED = "paused", "Paused"
        EXPIRED = "expired", "Expired"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscriptions",
    )
    stripe_customer_id = models.CharField(max_length=120, blank=True, db_index=True)
    stripe_subscription_id = models.CharField(
        max_length=120, unique=True, null=True, blank=True
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.INCOMPLETE,
    )
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    last_event_created = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("user", "status", "current_period_end")),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.plan or 'Premium'} ({self.get_status_display()})"

    @property
    def grants_premium_access(self) -> bool:
        return (
            self.status in {self.Status.ACTIVE, self.Status.TRIALING}
            and self.current_period_end is not None
            and self.current_period_end > timezone.now()
        )


class StripeEvent(models.Model):
    event_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=120)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-processed_at",)
        verbose_name = "Stripe event"
        verbose_name_plural = "Stripe events"

    def __str__(self) -> str:
        return f"{self.event_type} ({self.event_id})"
