"""Module 5 — the live CV builder and its autosave endpoint."""

from __future__ import annotations

from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import Subscription, SubscriptionPlan
from apps.cvs.forms import CVCreateForm, CVSettingsForm
from apps.cvs.models import CV, CVTemplate, Skill
from apps.core.models import UserActivity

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
        self.assertContains(response, 'id="id_primary_color"')
        self.assertContains(response, 'id="id_accent_color"')
        self.assertContains(response, 'id="id_font_family"')
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, 'role="tabpanel"')
        self.assertContains(response, "Review & download")
        self.assertContains(response, "Save & continue")
        self.assertContains(response, "Content quality review")
        self.assertContains(response, "ATS-safe review")
        self.assertContains(response, "vacancy-match-description")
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

    def test_preview_uses_selected_language_and_custom_appearance(self):
        self.cv.language = CV.Language.DE
        self.cv.primary_color = "#224466"
        self.cv.accent_color = "#CCAA00"
        self.cv.font_family = CV.FontFamily.GEORGIA
        self.cv.save()

        response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ep-cv-font-georgia")
        self.assertContains(response, "--cv-primary: #224466")
        self.assertContains(response, "--cv-accent: #CCAA00")
        self.assertContains(response, "Profil")
        self.assertContains(response, "Fähigkeiten")

    def test_corporate_and_two_column_templates_are_selectable_and_render(self):
        template_choices = CVCreateForm().fields["template"].choices
        self.assertIn(("corporate", "Corporate"), template_choices)
        self.assertIn(("two_column", "Two column"), template_choices)

        for template in ("corporate", "two_column"):
            with self.subTest(template=template):
                self.cv.template = template
                self.cv.save()
                response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))
                self.assertContains(response, f"ep-cv-preview-{template}")

        self.cv.summary = "A concise professional profile."
        self.cv.save()
        response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))
        self.assertContains(response, "cv-print-sheet cv-print-two_column")
        self.assertContains(response, "cv-print-section cv-print-profile")


class PremiumTemplateBuilderTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = self.create_cv(owner=self.user)
        self.premium_plan = SubscriptionPlan.objects.get(slug="premium-monthly")

    def test_free_user_keeps_free_layouts_and_premium_cv_exports_as_free_layout(self):
        create_form = CVCreateForm(user=self.user)
        self.assertIn(("europass", "Europass classic"), create_form.fields["template"].choices)
        self.assertNotIn(
            ("executive", "Executive"),
            create_form.fields["template"].choices,
        )

        self.cv.template = CV.Template.EXECUTIVE
        self.cv.save()
        builder_response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))
        self.assertContains(builder_response, "ep-cv-preview-europass")
        self.assertContains(builder_response, "Premium layout")

        print_response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))
        self.assertEqual(print_response.status_code, 200)
        self.assertContains(print_response, "cv-print-sheet cv-print-europass")
        self.assertContains(print_response, "free Europass layout")

    def test_active_subscriber_can_select_and_use_premium_layouts(self):
        Subscription.objects.create(
            user=self.user,
            plan=self.premium_plan,
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        create_form = CVCreateForm(user=self.user)
        self.assertIn(("executive", "Executive"), create_form.fields["template"].choices)
        self.assertIn(("creative", "Creative"), create_form.fields["template"].choices)
        self.assertIn(("portfolio", "Portfolio"), create_form.fields["template"].choices)

        self.cv.template = CV.Template.EXECUTIVE
        self.cv.save()
        builder_response = self.client.get(reverse("cvs:builder", args=[self.cv.pk]))
        print_response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))
        self.assertContains(builder_response, "ep-cv-preview-executive")
        self.assertContains(print_response, "cv-print-sheet cv-print-executive")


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
                "primary_color": "#224466",
                "accent_color": "#CCAA00",
                "font_family": "georgia",
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Saved")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")

        self.cv.refresh_from_db()
        self.assertEqual(self.cv.title, "Analyst — Berlin")
        self.assertEqual(self.cv.template, "minimal")
        self.assertEqual(self.cv.language, "fr")
        self.assertEqual(self.cv.primary_color, "#224466")
        self.assertEqual(self.cv.accent_color, "#CCAA00")
        self.assertEqual(self.cv.font_family, "georgia")
        self.assertEqual(self.cv.summary, "Original summary")

    def test_template_choices_follow_admin_availability_and_labels(self):
        template = CVTemplate.objects.get(pk="modern")
        template.name = "Studio layout"
        template.is_active = False
        template.save()

        create_form = CVCreateForm()
        self.assertNotIn(("modern", "Studio layout"), create_form.fields["template"].choices)

        self.cv.template = "modern"
        self.cv.save()
        edit_form = CVSettingsForm(instance=self.cv)
        self.assertIn(("modern", "Studio layout"), edit_form.fields["template"].choices)
        self.assertEqual(self.cv.template_name, "Studio layout")

    def test_repeated_autosave_edits_are_coalesced_in_activity(self):
        data = {"scope": "summary", "summary": "First change."}
        self.post(data)
        self.post({**data, "summary": "Second change."})

        self.assertEqual(
            UserActivity.objects.filter(
                user=self.user, cv=self.cv, event=UserActivity.Event.CV_UPDATED
            ).count(),
            1,
        )

    def test_settings_scope_reports_errors(self):
        response = self.post({"scope": "settings", "title": "", "template": "bogus"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not saved")
        self.assertNotIn("HX-Trigger-After-Settle", response)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.title, "Draft")

    def test_settings_scope_rejects_invalid_custom_color(self):
        response = self.post(
            {
                "scope": "settings",
                "title": "Draft",
                "template": "europass",
                "primary_color": "red",
                "accent_color": "#FFCC00",
                "font_family": "inter",
            }
        )

        self.assertContains(response, "Not saved")
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.primary_color, "#003399")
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
