from __future__ import annotations

import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseServerError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.cvs.models import CVTemplate
from apps.core.models import AISettings

from .entitlements import has_premium_access
from .models import Subscription, SubscriptionPlan
from .services import (
    BillingUnavailable,
    create_checkout_session,
    create_portal_session,
    process_stripe_event,
    stripe_configured,
)

logger = logging.getLogger(__name__)


@require_GET
def plans(request):
    subscription = None
    premium_access = False
    if request.user.is_authenticated:
        subscription = (
            Subscription.objects.filter(
                user=request.user,
            )
            .select_related("plan")
            .first()
        )
        premium_access = has_premium_access(request.user)

    return render(
        request,
        "billing/plans.html",
        {
            "plans": SubscriptionPlan.objects.filter(
                is_active=True, amount_minor__gt=0
            ),
            "premium_templates": CVTemplate.objects.filter(
                is_active=True, is_premium=True
            ),
            "subscription": subscription,
            "premium_access": premium_access,
            "stripe_configured": stripe_configured(),
            "ai_configured": AISettings.load().is_configured,
        },
    )


@login_required
@require_POST
def checkout(request, plan_slug):
    if has_premium_access(request.user):
        messages.info(request, "Your Premium subscription is already active.")
        return redirect("billing:plans")

    plan = get_object_or_404(SubscriptionPlan, slug=plan_slug, is_active=True)
    try:
        session = create_checkout_session(request, request.user, plan)
    except BillingUnavailable as error:
        messages.error(request, str(error))
        return redirect("billing:plans")
    except stripe.StripeError:
        logger.exception("Stripe could not create a checkout session for user %s.", request.user.pk)
        messages.error(request, "Checkout could not be started. Please try again later.")
        return redirect("billing:plans")

    if not session.url:
        logger.error("Stripe returned a checkout session without a URL for user %s.", request.user.pk)
        messages.error(request, "Checkout could not be started. Please try again later.")
        return redirect("billing:plans")
    return redirect(session.url)


@login_required
@require_POST
def portal(request):
    subscription = (
        Subscription.objects.filter(user=request.user)
        .exclude(stripe_customer_id="")
        .first()
    )
    if subscription is None:
        messages.error(request, "There is no Stripe billing account to manage yet.")
        return redirect("billing:plans")
    try:
        session = create_portal_session(request, subscription)
    except BillingUnavailable as error:
        messages.error(request, str(error))
        return redirect("billing:plans")
    except stripe.StripeError:
        logger.exception("Stripe could not create a portal session for user %s.", request.user.pk)
        messages.error(request, "Billing management could not be opened. Please try again later.")
        return redirect("billing:plans")

    if not session.url:
        logger.error("Stripe returned a portal session without a URL for user %s.", request.user.pk)
        messages.error(request, "Billing management could not be opened. Please try again later.")
        return redirect("billing:plans")
    return redirect(session.url)


@login_required
@require_GET
def success(request):
    return render(request, "billing/success.html")


@csrf_exempt
@require_POST
def stripe_webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET:
        logger.error("Stripe webhook received but STRIPE_WEBHOOK_SECRET is not configured.")
        return HttpResponseServerError("Payment processing is not configured.")
    try:
        event = stripe.Webhook.construct_event(
            request.body,
            request.headers.get("Stripe-Signature", ""),
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponseBadRequest("Invalid Stripe webhook signature or payload.")

    process_stripe_event(event)
    return HttpResponse("ok")
