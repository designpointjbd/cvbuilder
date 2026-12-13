from __future__ import annotations

import io
from urllib.error import HTTPError
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.core.ai import AIQuotaExhausted, AIRateLimited, complete
from apps.core.models import AISettings

User = get_user_model()


class AISettingsAdminTests(TestCase):
    def setUp(self):
        self.config = AISettings.objects.create(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="secret-key",
        )

    def test_only_superusers_can_open_ai_configuration_admin(self):
        staff = User.objects.create_user(
            email="staff@example.com", password="Password123!", is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.get(
            reverse("admin:core_aisettings_change", args=[self.config.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_api_key_is_masked_in_admin_form(self):
        admin = User.objects.create_superuser(
            email="admin@example.com", password="Password123!"
        )
        self.client.force_login(admin)

        response = self.client.get(
            reverse("admin:core_aisettings_change", args=[self.config.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'type="password"')
        self.assertNotContains(response, "secret-key")

    def test_blank_api_key_preserves_existing_key(self):
        admin = User.objects.create_superuser(
            email="admin@example.com", password="Password123!"
        )
        self.client.force_login(admin)
        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "api_url": self.config.api_url,
                "model": "updated-model",
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.api_key, "secret-key")
        self.assertEqual(self.config.model, "updated-model")

    def test_privacy_page_explains_ai_data_sharing(self):
        response = self.client.get(reverse("core:privacy"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AI-assisted features")
        self.assertContains(response, "AI provider configured by the site administrator")
        self.assertContains(response, "Cover letters and ATS reviews")
        self.assertContains(response, "job description you paste")


class AIProviderErrorTests(TestCase):
    def setUp(self):
        self.config = AISettings(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="test-key",
        )

    def provider_error(self, status, body):
        return HTTPError(
            self.config.api_url,
            status,
            "provider error",
            hdrs=None,
            fp=io.BytesIO(body.encode("utf-8")),
        )

    def test_quota_error_code_on_http_429_is_quota_exhaustion(self):
        error = self.provider_error(
            429, '{"error":{"code":"insufficient_quota"}}'
        )
        with patch("apps.core.ai.urlopen", side_effect=error):
            with self.assertRaises(AIQuotaExhausted):
                complete(self.config, system_prompt="system", user_prompt="user", max_tokens=10)

    def test_generic_http_429_is_transient_rate_limit(self):
        error = self.provider_error(429, '{"error":{"code":"rate_limit_exceeded"}}')
        with patch("apps.core.ai.urlopen", side_effect=error):
            with self.assertRaises(AIRateLimited):
                complete(self.config, system_prompt="system", user_prompt="user", max_tokens=10)
