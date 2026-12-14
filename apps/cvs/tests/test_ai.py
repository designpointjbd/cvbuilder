from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import Subscription, SubscriptionPlan
from apps.core.ai import AIQuotaExhausted, AIRateLimited
from apps.core.models import AISettings
from apps.cvs.models import CV
from apps.cvs.ai import vacancy_match

from .base import CVTestMixin


class VacancyMatchTests(CVTestMixin, TestCase):
    def test_vacancy_match_is_local_advisory_keyword_overlap(self):
        cv = self.create_cv(
            summary="Python developer with Django and SQL experience.",
            target_role="Python Developer",
        )
        result = vacancy_match(
            cv,
            "We need a Python developer with Django, PostgreSQL and AWS experience.",
        )
        self.assertTrue(result["provided"])
        self.assertGreater(result["score"], 0)
        self.assertLessEqual(result["score"], 100)


class CVAIAssistanceTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = self.create_cv(owner=self.user, summary="Keep this summary.")
        Subscription.objects.create(
            user=self.user,
            plan=SubscriptionPlan.objects.get(slug="premium-monthly"),
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )

    def configure_ai(self):
        return AISettings.objects.create(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="test-key",
        )

    def enable_ai(self):
        self.user.ai_mode = True
        self.user.ai_data_sharing_consent_at = timezone.now()
        self.user.save(update_fields=("ai_mode", "ai_data_sharing_consent_at"))

    def assist(self, task="summary", *, job_description=None, **headers):
        data = {"task": task}
        if job_description is not None:
            data["job_description"] = job_description
        return self.client.post(
            reverse("cvs:ai_assist", args=[self.cv.pk]),
            data,
            **headers,
        )

    def test_ai_mode_requires_configuration_and_consent(self):
        url = reverse("cvs:ai_mode", args=[self.cv.pk])
        self.configure_ai()

        response = self.client.post(url, {"mode": "ai"})
        self.assertRedirects(
            response,
            f"{reverse('cvs:builder', args=[self.cv.pk])}?step=summary",
            fetch_redirect_response=False,
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.ai_mode)
        self.assertIsNone(self.user.ai_data_sharing_consent_at)

        response = self.client.post(url, {"mode": "ai", "consent": "on"})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.ai_mode)
        self.assertIsNotNone(self.user.ai_data_sharing_consent_at)

    def test_ai_mode_cannot_be_enabled_without_admin_configuration(self):
        response = self.client.post(
            reverse("cvs:ai_mode", args=[self.cv.pk]),
            {"mode": "ai", "consent": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.ai_mode)

    def test_manual_mode_remains_available_if_admin_disables_ai(self):
        self.enable_ai()

        response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Switch to manual")
        self.assertNotContains(response, "Generate summary draft")

    def test_summary_is_returned_as_a_draft_without_changing_cv(self):
        config = self.configure_ai()
        self.enable_ai()

        with patch("apps.cvs.views.generate_summary", return_value="<draft>") as generate:
            response = self.assist("summary", **self.htmx_headers())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;draft&gt;", html=False)
        self.assertContains(response, "Use this draft")
        generate.assert_called_once_with(self.cv, config)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_suggestions_are_returned_without_changing_cv(self):
        self.configure_ai()
        self.enable_ai()

        with patch(
            "apps.cvs.views.suggest_improvements",
            return_value="<suggestion>",
        ) as suggest:
            response = self.assist("suggestions", **self.htmx_headers())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;suggestion&gt;", html=False)
        self.assertContains(response, "suggestions only")
        suggest.assert_called_once()
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_cover_letter_uses_job_description_and_is_not_saved_to_cv(self):
        config = self.configure_ai()
        self.enable_ai()
        job_description = "Seeking a data analyst with SQL experience."

        with patch(
            "apps.cvs.views.generate_cover_letter",
            return_value="Dear [Hiring Manager],\nI am interested.",
        ) as generate:
            response = self.assist(
                "cover_letter",
                job_description=job_description,
                **self.htmx_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cover-letter draft")
        self.assertContains(response, "Dear [Hiring Manager],")
        generate.assert_called_once_with(self.cv, config, job_description)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_cover_letter_requires_job_description(self):
        self.configure_ai()
        self.enable_ai()

        with patch("apps.cvs.views.generate_cover_letter") as generate:
            response = self.assist("cover_letter", **self.htmx_headers())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Paste a job description")
        generate.assert_not_called()

    def test_ats_review_includes_readiness_checks_and_optional_job_context(self):
        config = self.configure_ai()
        self.enable_ai()
        job_description = "Looking for a project manager."

        with patch(
            "apps.cvs.views.review_ats",
            return_value="Overall: Add relevant evidence.",
        ) as review:
            response = self.assist(
                "ats_check",
                job_description=job_description,
                **self.htmx_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Content completeness checks")
        self.assertContains(response, "Missing:")
        self.assertContains(response, "Overall: Add relevant evidence.")
        review.assert_called_once_with(self.cv, config, job_description)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_job_description_limit_is_enforced(self):
        self.configure_ai()
        self.enable_ai()

        with patch("apps.cvs.views.review_ats") as review:
            response = self.assist(
                "ats_check",
                job_description="x" * 8001,
                **self.htmx_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "8000 characters or fewer")
        review.assert_not_called()

    def test_user_can_switch_back_to_manual_mode(self):
        self.configure_ai()
        self.enable_ai()

        response = self.client.post(
            reverse("cvs:ai_mode", args=[self.cv.pk]),
            {"mode": "manual"},
        )

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.ai_mode)

    def test_confirmed_quota_exhaustion_switches_to_manual_without_cv_changes(self):
        self.configure_ai()
        self.enable_ai()

        with patch(
            "apps.cvs.views.generate_summary", side_effect=AIQuotaExhausted
        ):
            response = self.assist()

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.cv.refresh_from_db()
        self.assertFalse(self.user.ai_mode)
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_transient_rate_limit_preserves_ai_mode_and_cv(self):
        self.configure_ai()
        self.enable_ai()

        with patch("apps.cvs.views.generate_summary", side_effect=AIRateLimited):
            response = self.assist()

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.cv.refresh_from_db()
        self.assertTrue(self.user.ai_mode)
        self.assertEqual(self.cv.summary, "Keep this summary.")

    def test_ai_assistance_requires_mode_and_consent(self):
        self.configure_ai()

        with patch("apps.cvs.views.generate_summary") as generate:
            response = self.assist()

        self.assertEqual(response.status_code, 302)
        generate.assert_not_called()

    def test_ai_assistance_cannot_access_another_users_cv(self):
        other = self.create_user("other@example.com")
        cv = self.create_cv(owner=other)

        response = self.client.post(
            reverse("cvs:ai_assist", args=[cv.pk]), {"task": "summary"}
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(CV.objects.get(pk=cv.pk).summary)

    def test_ai_tools_require_active_premium_subscription(self):
        Subscription.objects.filter(user=self.user).delete()
        self.configure_ai()

        response = self.client.post(
            reverse("cvs:ai_mode", args=[self.cv.pk]),
            {"mode": "ai", "consent": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.ai_mode)

        self.enable_ai()
        with patch("apps.cvs.views.generate_summary") as generate:
            response = self.assist("summary")

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.ai_mode)
        generate.assert_not_called()
