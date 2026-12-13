from __future__ import annotations

import logging
from datetime import UTC, datetime

import stripe
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User

from .models import StripeEvent, Subscription, SubscriptionPlan

logger = logging.getLogger(__name__)


class BillingUnavailable(Exception):
    pass


def stripe_configured() -> bool:
    return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET)


def create_checkout_session(request, user, plan: SubscriptionPlan):
    if not settings.STRIPE_SECRET_KEY:
        raise BillingUnavailable("Online payments are not configured.")
    if not plan.is_active or plan.amount_minor <= 0:
        raise BillingUnavailable("This subscription plan is not available yet.")

    stripe.api_key = settings.STRIPE_SECRET_KEY
    metadata = {"user_id": str(user.pk), "plan_slug": plan.slug}
    params = {
        "mode": "subscription",
        "line_items": [
            {
                "price_data": {
                    "currency": plan.currency,
                    "unit_amount": plan.amount_minor,
                    "recurring": {"interval": plan.interval},
                    "product_data": {
                        "name": plan.name,
                        "description": plan.description or "Premium CV templates and AI tools",
                    },
                },
                "quantity": 1,
            }
        ],
        "success_url": (
            f"{request.build_absolute_uri(reverse('billing:success'))}?session_id="
            "{CHECKOUT_SESSION_ID}"
        ),
        "cancel_url": request.build_absolute_uri(reverse("billing:plans")),
        "client_reference_id": str(user.pk),
        "metadata": metadata,
        "subscription_data": {"metadata": metadata},
    }

    customer_id = (
        Subscription.objects.filter(user=user)
        .exclude(stripe_customer_id="")
        .values_list("stripe_customer_id", flat=True)
        .first()
    )
    if customer_id:
        params["customer"] = customer_id
    else:
        params["customer_email"] = user.email
    return stripe.checkout.Session.create(**params)


def create_portal_session(request, subscription: Subscription):
    if not settings.STRIPE_SECRET_KEY:
        raise BillingUnavailable("Online payments are not configured.")
    if not subscription.stripe_customer_id:
        raise BillingUnavailable("No Stripe customer account is linked to this subscription.")

    stripe.api_key = settings.STRIPE_SECRET_KEY
    return stripe.billing_portal.Session.create(
        customer=subscription.stripe_customer_id,
        return_url=request.build_absolute_uri(reverse("billing:plans")),
    )


def _value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _period_end(timestamp):
    if not timestamp:
        return None
    return datetime.fromtimestamp(int(timestamp), tz=UTC)


def _upsert_subscription(
    payload, *, subscription_id=None, default_user_id=None, event_created=0
):
    subscription_id = subscription_id or _value(payload, "id")
    if not subscription_id:
        return

    existing = Subscription.objects.filter(
        stripe_subscription_id=subscription_id
    ).first()
    if existing and event_created and event_created < existing.last_event_created:
        return
    metadata = _value(payload, "metadata", {}) or {}
    user_id = _value(metadata, "user_id") or default_user_id
    user = existing.user if existing else User.objects.filter(pk=user_id).first()
    if user is None:
        logger.warning(
            "Ignoring Stripe subscription %s because its user metadata is missing or unknown.",
            subscription_id,
        )
        return

    plan_slug = _value(metadata, "plan_slug")
    plan = (
        SubscriptionPlan.objects.filter(slug=plan_slug).first()
        if plan_slug
        else (existing.plan if existing else None)
    )
    if plan is None:
        logger.error(
            "Stripe subscription %s references an unknown plan %r.",
            subscription_id,
            plan_slug,
        )
    raw_status = _value(payload, "status", Subscription.Status.INCOMPLETE)
    valid_statuses = {status for status, _ in Subscription.Status.choices}
    status = raw_status if raw_status in valid_statuses else Subscription.Status.INCOMPLETE
    customer_id = _value(payload, "customer")
    if isinstance(customer_id, dict):
        customer_id = customer_id.get("id", "")
    elif hasattr(customer_id, "id"):
        customer_id = customer_id.id

    defaults = {
        "user": user,
        "plan": plan,
        "stripe_customer_id": customer_id or "",
        "status": status,
        "current_period_end": _period_end(_value(payload, "current_period_end")),
        "cancel_at_period_end": bool(_value(payload, "cancel_at_period_end", False)),
        "last_event_created": max(
            event_created, existing.last_event_created if existing else 0
        ),
    }
    Subscription.objects.update_or_create(
        stripe_subscription_id=subscription_id,
        defaults=defaults,
    )


def _process_checkout_session(payload):
    subscription_id = _value(payload, "subscription")
    if isinstance(subscription_id, dict):
        subscription_id = subscription_id.get("id")
    elif hasattr(subscription_id, "id"):
        subscription_id = subscription_id.id
    if not subscription_id:
        logger.warning("Ignoring completed Stripe checkout without a subscription ID.")
        return
    metadata = _value(payload, "metadata", {}) or {}
    existing = Subscription.objects.filter(
        stripe_subscription_id=subscription_id
    ).first()
    if existing:
        customer_id = _value(payload, "customer")
        if hasattr(customer_id, "id"):
            customer_id = customer_id.id
        if customer_id and not existing.stripe_customer_id:
            existing.stripe_customer_id = customer_id
            existing.save(update_fields=("stripe_customer_id", "updated_at"))
        return
    _upsert_subscription(
        {
            "id": subscription_id,
            "metadata": metadata,
            "customer": _value(payload, "customer"),
            "status": Subscription.Status.INCOMPLETE,
        },
        default_user_id=_value(payload, "client_reference_id"),
    )


def process_stripe_event(event) -> bool:
    event_id = _value(event, "id")
    event_type = _value(event, "type")
    if not event_id or not event_type:
        raise ValueError("Stripe event is missing its identifier or type.")

    with transaction.atomic():
        _, created = StripeEvent.objects.get_or_create(
            event_id=event_id,
            defaults={"event_type": event_type},
        )
        if not created:
            return False

        payload = _value(_value(event, "data", {}), "object", {})
        event_created = int(_value(event, "created", 0) or 0)
        if event_type == "checkout.session.completed":
            _process_checkout_session(payload)
        elif event_type in {
            "customer.subscription.created",
            "customer.subscription.updated",
            "customer.subscription.deleted",
        }:
            _upsert_subscription(payload, event_created=event_created)
        elif event_type in {"invoice.paid", "invoice.payment_failed"}:
            subscription_id = _value(payload, "subscription")
            if isinstance(subscription_id, dict):
                subscription_id = subscription_id.get("id")
            if hasattr(subscription_id, "id"):
                subscription_id = subscription_id.id
            if subscription_id:
                subscription = Subscription.objects.filter(
                    stripe_subscription_id=subscription_id
                ).first()
                if (
                    subscription
                    and event_created >= subscription.last_event_created
                ):
                    subscription.status = (
                        Subscription.Status.ACTIVE
                        if event_type == "invoice.paid"
                        else Subscription.Status.PAST_DUE
                    )
                    subscription.last_event_created = event_created
                    subscription.save(
                        update_fields=("status", "last_event_created", "updated_at")
                    )
    return True
