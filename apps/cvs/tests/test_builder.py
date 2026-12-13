"""Module 5 — the live CV builder and its autosave endpoint."""

from __future__ import annotations

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.cvs.models import CV, Skill

from .base import CVTestMixin


class BuilderAccessTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)

    def test_builder_new_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("cvs:builder_new"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_builder_requires_login(self):
        cv = self.create_cv(owner=self.user)
        self.client.logout()
        response = self.client.get(reverse("cvs:builder", args=[cv.pk]))
        self.assertEqual(response.status_code, 302)

    def test_builder_hides_other_peoples_cvs(self):
        other = self.create_user("other@example.com")
        cv = self.create_cv(owner=other)
        response = self.client.get(reverse("cvs:builder", args=[cv.pk]))
        self.assertEqual(response.status_code, 404)

    def test_autosave_hides_other_peoples_cvs(self):
        other = self.create_user("other@example.com")
        cv = self.create_cv(owner=other)
        response = self.client.post(
            reverse("cvs:autosave", args=[cv.pk]),
            {"scope": "settings", "title": "Stolen"},
            **self.htmx_headers(),
        )
        self.assertEqual(response.status_code, 404)
        cv.refresh_from_db()
        self.assertNotEqual(cv.title, "Stolen")


class BuilderNewTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)

    def test_renders_step_one(self):
        response = self.client.get(reverse("cvs:builder_new"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Build your CV step by step")
        self.assertContains(response, "Step 1 of")
        self.assertContains(response, 'name="title"')
        # The next steps are previewed before the CV exists.
        self.assertContains(response, "Professional summary")

    def test_creates_cv_and_opens_personal_step(self):
        response = self.client.post(
            reverse("cvs:builder_new"),
            {
                "title": "Frontend — Berlin",
                "target_role": "Frontend Developer",
                "template": "modern",
                "language": "de",
            },
        )
        cv = CV.objects.get(owner=self.user)
        self.assertEqual(cv.title, "Frontend — Berlin")
        self.assertEqual(cv.template, "modern")
        self.assertEqual(cv.language, "de")
        self.assertEqual(cv.email, self.user.email)
        self.assertRedirects(
            response,
            f"{reverse('cvs:builder', args=[cv.pk])}?step=personal",
            fetch_redirect_response=False,
        )

    def test_blank_title_becomes_untitled(self):
        self.client.post(reverse("cvs:builder_new"), {"title": "  "})
        self.assertEqual(CV.objects.get(owner=self.user).title, "Untitled CV")

    @override_settings(CV_MAX_PER_USER=1)
    def test_respects_cv_limit(self):
        self.create_cv(owner=self.user)
        response = self.client.post(
            reverse("cvs:builder_new"), {"title": "One too many"}
        )
        self.assertRedirects(response, reverse("cvs:list"))
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)


class BuilderPageTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user(first_name="Ada", last_name="Lovelace")
        self.client.force_login(self.user)
        self.cv = self.create_cv(owner=self.user, target_role="Analyst")
        Skill.objects.create(cv=self.cv, name="Python")

    def test_renders_every_step_and_the_preview(self):
        response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))
        self.assertEqual(response.status_code, 200)
        for slug in (
            "basics",
            "personal",
            "summary",
            "experience",
            "education",
            "skills",
            "languages",
            "extras",
        ):
            self.assertContains(response, f'data-builder-panel="{slug}"')
        self.assertContains(response, 'id="cv-preview"')
        self.assertContains(response, "builder-save-status")
        self.assertContains(response, "Python")

    def test_deep_link_activates_step(self):
        response = self.client.get(
            reverse("cvs:builder", args=[self.cv.pk]), {"step": "skills"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="step"')
        self.assertContains(response, 'data-step="skills"')

    def test_unknown_step_falls_back_to_basics(self):
        response = self.client.get(
            reverse("cvs:builder", args=[self.cv.pk]), {"step": "nope"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-step="nope"')

    def test_status_partial_reports_completion(self):
        response = self.client.get(
            reverse("cvs:builder_status", args=[self.cv.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "% complete")


class AutosaveTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = self.create_cv(
            owner=self.user, title="Draft", summary="Original summary", target_role="Dev"
        )

    def post(self, data, **extra):
        headers = self.htmx_headers()
        headers.update(extra)
        return self.client.post(
            reverse("cvs:autosave", args=[self.cv.pk]), data, **headers
        )

    def test_settings_scope_saves_and_preserves_summary(self):
        response = self.post(
            {
                "scope": "settings",
                "title": "Analyst — Berlin",
                "target_role": "Data Analyst",
                "template": "minimal",
                "language": "fr",
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Saved")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")

        self.cv.refresh_from_db()
        self.assertEqual(self.cv.title, "Analyst — Berlin")
        self.assertEqual(self.cv.template, "minimal")
        self.assertEqual(self.cv.language, "fr")
        self.assertEqual(self.cv.summary, "Original summary")

    def test_settings_scope_reports_errors(self):
        response = self.post({"scope": "settings", "title": "", "template": "bogus"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not saved")
        self.assertNotIn("HX-Trigger-After-Settle", response)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.title, "Draft")

    def test_blank_title_saves_as_untitled(self):
        response = self.post({"scope": "settings", "title": "   "})
        self.assertContains(response, "Saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.title, "Untitled CV")

    def test_summary_scope_saves_and_preserves_settings(self):
        response = self.post({"scope": "summary", "summary": "Fresh profile."})
        self.assertContains(response, "Saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Fresh profile.")
        self.assertEqual(self.cv.title, "Draft")
        self.assertEqual(self.cv.target_role, "Dev")

    def test_summary_scope_rejects_overlong_text(self):
        response = self.post({"scope": "summary", "summary": "x" * 1600})
        self.assertContains(response, "Not saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "Original summary")

    def test_personal_scope_saves(self):
        response = self.post(
            {
                "scope": "personal",
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
                "phone": "+1 555 0100",
                "address": "Arlington, VA",
            }
        )
        self.assertContains(response, "Saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.first_name, "Grace")
        self.assertEqual(self.cv.email, "grace@example.com")

    def test_personal_scope_reports_errors(self):
        response = self.post(
            {"scope": "personal", "first_name": "Grace", "email": "not-an-email"}
        )
        self.assertContains(response, "Not saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.first_name, "")

    def test_unknown_scope_is_a_404(self):
        response = self.post({"scope": "everything", "title": "Hack"})
        self.assertEqual(response.status_code, 404)

    def test_missing_scope_is_a_404(self):
        response = self.post({"title": "Hack"})
        self.assertEqual(response.status_code, 404)

    def test_non_htmx_submit_redirects_to_step(self):
        response = self.client.post(
            reverse("cvs:autosave", args=[self.cv.pk]),
            {"scope": "summary", "summary": "No JS."},
        )
        self.assertRedirects(
            response,
            f"{reverse('cvs:builder', args=[self.cv.pk])}?step=summary",
            fetch_redirect_response=False,
        )
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.summary, "No JS.")
