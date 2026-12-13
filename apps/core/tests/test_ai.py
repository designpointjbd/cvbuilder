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
        self.assertContains(response, 'class="ep-provider-table"')
        self.assertContains(response, "Google Gemini")
        self.assertContains(response, "DeepSeek")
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
                "provider": "openai-compatible",
                "api_url": self.config.api_url,
                "model": "updated-model",
                "api_key": "",
                "groq_api_key": "",
                "groq_model": "llama-3.3-70b-versatile",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.api_key, "secret-key")
        self.assertEqual(self.config.model, "updated-model")

    def test_groq_key_is_masked_and_configured_by_superuser(self):
        admin = User.objects.create_superuser(
            email="groq-admin@example.com", password="Password123!"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "provider": "groq",
                "groq_api_key": "gsk_test_secret",
                "groq_model": "llama-3.3-70b-versatile",
                "api_url": self.config.api_url,
                "model": self.config.model,
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.provider, "groq")
        self.assertEqual(self.config.groq_api_key, "gsk_test_secret")
        self.assertTrue(self.config.is_configured)
        self.assertEqual(
            self.config.effective_api_url,
            "https://api.groq.com/openai/v1/chat/completions",
        )
        self.assertEqual(
            self.config.effective_model,
            "llama-3.3-70b-versatile",
        )

        response = self.client.get(
            reverse("admin:core_aisettings_change", args=[self.config.pk])
        )
        self.assertContains(response, 'name="groq_api_key"')
        self.assertContains(response, 'type="password"')
        self.assertNotContains(response, "gsk_test_secret")

    def test_blank_groq_key_preserves_existing_key(self):
        admin = User.objects.create_superuser(
            email="groq-key-admin@example.com", password="Password123!"
        )
        self.config.provider = "groq"
        self.config.groq_api_key = "gsk_existing"
        self.config.save()
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "provider": "groq",
                "groq_api_key": "",
                "groq_model": "llama-3.3-70b-versatile",
                "api_url": self.config.api_url,
                "model": self.config.model,
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.groq_api_key, "gsk_existing")

    def test_gemini_key_is_masked_and_configured_by_superuser(self):
        admin = User.objects.create_superuser(
            email="gemini-admin@example.com", password="Password123!"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "provider": "gemini",
                "gemini_api_key": "AIza_test_secret",
                "gemini_model": "gemini-2.5-flash",
                "groq_api_key": "",
                "groq_model": "llama-3.3-70b-versatile",
                "api_url": self.config.api_url,
                "model": self.config.model,
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.provider, "gemini")
        self.assertEqual(self.config.gemini_api_key, "AIza_test_secret")
        self.assertTrue(self.config.is_configured)
        self.assertEqual(
            self.config.effective_api_url,
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        self.assertEqual(self.config.effective_model, "gemini-2.5-flash")

        response = self.client.get(
            reverse("admin:core_aisettings_change", args=[self.config.pk])
        )
        self.assertContains(response, 'name="gemini_api_key"')
        self.assertContains(response, 'type="password"')
        self.assertNotContains(response, "AIza_test_secret")

    def test_blank_gemini_key_preserves_existing_key(self):
        admin = User.objects.create_superuser(
            email="gemini-key-admin@example.com", password="Password123!"
        )
        self.config.provider = "gemini"
        self.config.gemini_api_key = "AIza_existing"
        self.config.save()
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "provider": "gemini",
                "gemini_api_key": "",
                "gemini_model": "gemini-2.5-flash",
                "groq_api_key": "",
                "groq_model": "llama-3.3-70b-versatile",
                "api_url": self.config.api_url,
                "model": self.config.model,
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.gemini_api_key, "AIza_existing")

    def test_deepseek_key_is_masked_and_configured_by_superuser(self):
        admin = User.objects.create_superuser(
            email="deepseek-admin@example.com", password="Password123!"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:core_aisettings_change", args=[self.config.pk]),
            {
                "enabled": "on",
                "provider": "deepseek",
                "deepseek_api_key": "deepseek_test_secret",
                "deepseek_model": "deepseek-chat",
                "gemini_api_key": "",
                "gemini_model": "gemini-2.5-flash",
                "groq_api_key": "",
                "groq_model": "llama-3.3-70b-versatile",
                "api_url": self.config.api_url,
                "model": self.config.model,
                "api_key": "",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.provider, "deepseek")
        self.assertEqual(self.config.deepseek_api_key, "deepseek_test_secret")
        self.assertTrue(self.config.is_configured)
        self.assertEqual(
            self.config.effective_api_url,
            "https://api.deepseek.com/chat/completions",
        )
        self.assertEqual(self.config.effective_model, "deepseek-chat")

        response = self.client.get(
            reverse("admin:core_aisettings_change", args=[self.config.pk])
        )
        self.assertContains(response, 'name="deepseek_api_key"')
        self.assertContains(response, 'type="password"')
        self.assertNotContains(response, "deepseek_test_secret")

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

    def test_groq_config_uses_groq_endpoint_model_and_key(self):
        groq = AISettings(
            enabled=True,
            provider="groq",
            groq_api_key="gsk_test",
            groq_model="llama-3.3-70b-versatile",
        )

        with patch("apps.core.ai.urlopen") as urlopen:
            response = urlopen.return_value.__enter__.return_value
            response.read.return_value = (
                b'{"choices":[{"message":{"content":"Groq draft"}}]}'
            )

            result = complete(
                groq,
                system_prompt="system",
                user_prompt="user",
                max_tokens=10,
            )

        self.assertEqual(result, "Groq draft")
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://api.groq.com/openai/v1/chat/completions",
        )

    def test_gemini_config_uses_gemini_endpoint_model_and_key(self):
        gemini = AISettings(
            enabled=True,
            provider="gemini",
            gemini_api_key="AIza_test",
            gemini_model="gemini-2.5-flash",
        )

        with patch("apps.core.ai.urlopen") as urlopen:
            response = urlopen.return_value.__enter__.return_value
            response.read.return_value = (
                b'{"choices":[{"message":{"content":"Gemini draft"}}]}'
            )

            result = complete(
                gemini,
                system_prompt="system",
                user_prompt="user",
                max_tokens=10,
            )

        self.assertEqual(result, "Gemini draft")
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        self.assertIn("Bearer AIza_test", str(request.headers))

    def test_deepseek_config_uses_deepseek_endpoint_model_and_key(self):
        deepseek = AISettings(
            enabled=True,
            provider="deepseek",
            deepseek_api_key="deepseek_test",
            deepseek_model="deepseek-chat",
        )

        with patch("apps.core.ai.urlopen") as urlopen:
            response = urlopen.return_value.__enter__.return_value
            response.read.return_value = (
                b'{"choices":[{"message":{"content":"DeepSeek draft"}}]}'
            )

            result = complete(
                deepseek,
                system_prompt="system",
                user_prompt="user",
                max_tokens=10,
            )

        self.assertEqual(result, "DeepSeek draft")
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://api.deepseek.com/chat/completions",
        )
        self.assertIn("Bearer deepseek_test", str(request.headers))
