from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .entitlements import has_premium_access
from .models import StripeEvent, Subscription, SubscriptionPlan
from .services import process_stripe_event

User = get_user_model()


class BillingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="billing@example.com",
            password="S3curePass!2026",
        )
        self.client.force_login(self.user)
        self.plan = SubscriptionPlan.objects.get(slug="premium-monthly")
        self.plan.amount_minor = 700
        self.plan.is_active = True
        self.plan.save()

    def test_plans_page_shows_free_access_and_premium_benefits(self):
        response = self.client.get(reverse("billing:plans"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CV editing and PDF downloads stay free")
        self.assertContains(response, "Premium Monthly")
        self.assertContains(response, "AI summaries, suggestions")

    @override_settings(STRIPE_SECRET_KEY="sk_test_example", STRIPE_WEBHOOK_SECRET="whsec_example")
    @patch("apps.billing.services.stripe.checkout.Session.create")
    def test_checkout_creates_stripe_subscription_session(self, create_session):
        create_session.return_value = SimpleNamespace(url="https://checkout.stripe.test/session")

        response = self.client.post(
            reverse("billing:checkout", args=[self.plan.slug])
        )

        self.assertRedirects(
            response,
            "https://checkout.stripe.test/session",
            fetch_redirect_response=False,
        )
        params = create_session.call_args.kwargs
        self.assertEqual(params["mode"], "subscription")
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 700)
        self.assertEqual(params["line_items"][0]["price_data"]["recurring"]["interval"], "month")
        self.assertEqual(params["metadata"]["user_id"], str(self.user.pk))
        self.assertIn("CHECKOUT_SESSION_ID", params["success_url"])

    @override_settings(STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
    def test_checkout_stays_disabled_without_provider_configuration(self):
        response = self.client.post(
            reverse("billing:checkout", args=[self.plan.slug])
        )

        self.assertRedirects(
            response,
            reverse("billing:plans"),
            fetch_redirect_response=False,
        )
        self.assertFalse(Subscription.objects.exists())

    @override_settings(STRIPE_SECRET_KEY="sk_test_example")
    @patch("apps.billing.services.stripe.billing_portal.Session.create")
    def test_subscription_portal_uses_linked_stripe_customer(self, create_session):
        create_session.return_value = SimpleNamespace(url="https://billing.stripe.test/portal")
        Subscription.objects.create(
            user=self.user,
            plan=self.plan,
            stripe_customer_id="cus_portal_customer",
            stripe_subscription_id="sub_portal_customer",
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )

        response = self.client.post(reverse("billing:portal"))

        self.assertRedirects(
            response,
            "https://billing.stripe.test/portal",
            fetch_redirect_response=False,
        )
        self.assertEqual(
            create_session.call_args.kwargs["customer"],
            "cus_portal_customer",
        )

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_signed_webhook_activates_subscription_and_is_idempotent(self):
        period_end = int((timezone.now() + timedelta(days=30)).timestamp())
        event = {
            "id": "evt_test_subscription",
            "type": "customer.subscription.created",
            "data": {
                "object": {
                    "id": "sub_test_subscription",
                    "customer": "cus_test_customer",
                    "status": "active",
                    "current_period_end": period_end,
                    "cancel_at_period_end": False,
                    "metadata": {
                        "user_id": str(self.user.pk),
                        "plan_slug": self.plan.slug,
                    },
                }
            },
        }
        with patch("apps.billing.views.stripe.Webhook.construct_event", return_value=event):
            first = self.client.post(
                reverse("billing:stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )
            second = self.client.post(
                reverse("billing:stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        subscription = Subscription.objects.get(
            stripe_subscription_id="sub_test_subscription"
        )
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)
        self.assertEqual(subscription.stripe_customer_id, "cus_test_customer")
        self.assertTrue(has_premium_access(self.user))
        self.assertEqual(StripeEvent.objects.count(), 1)

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_invalid_webhook_signature_is_rejected(self):
        with patch(
            "apps.billing.views.stripe.Webhook.construct_event",
            side_effect=ValueError("invalid signature"),
        ):
            response = self.client.post(
                reverse("billing:stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="invalid",
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(StripeEvent.objects.exists())

    def test_expired_subscription_does_not_grant_premium_access(self):
        Subscription.objects.create(
            user=self.user,
            plan=self.plan,
            stripe_subscription_id="sub_expired",
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() - timedelta(seconds=1),
        )

        self.assertFalse(has_premium_access(self.user))

    def test_late_checkout_completion_does_not_downgrade_active_subscription(self):
        subscription = Subscription.objects.create(
            user=self.user,
            plan=self.plan,
            stripe_customer_id="cus_test_customer",
            stripe_subscription_id="sub_ordered",
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )

        process_stripe_event(
            {
                "id": "evt_late_checkout",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "subscription": subscription.stripe_subscription_id,
                        "customer": subscription.stripe_customer_id,
                        "client_reference_id": str(self.user.pk),
                        "metadata": {
                            "user_id": str(self.user.pk),
                            "plan_slug": self.plan.slug,
                        },
                    }
                },
            }
        )

        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)
        self.assertTrue(has_premium_access(self.user))

    def test_out_of_order_subscription_events_do_not_restore_stale_status(self):
        period_end = int((timezone.now() + timedelta(days=30)).timestamp())
        common = {
            "id": "sub_order_guard",
            "customer": "cus_order_guard",
            "current_period_end": period_end,
            "metadata": {
                "user_id": str(self.user.pk),
                "plan_slug": self.plan.slug,
            },
        }
        process_stripe_event(
            {
                "id": "evt_newer_active",
                "type": "customer.subscription.updated",
                "created": 200,
                "data": {"object": {**common, "status": "active"}},
            }
        )
        process_stripe_event(
            {
                "id": "evt_older_canceled",
                "type": "customer.subscription.deleted",
                "created": 100,
                "data": {"object": {**common, "status": "canceled"}},
            }
        )

        subscription = Subscription.objects.get(
            stripe_subscription_id="sub_order_guard"
        )
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)
        self.assertEqual(subscription.last_event_created, 200)
