"""Module 2 — CV library: CRUD, ownership, limits and HTMX behaviour."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import MasterProfile, ProfileAdditionalEntry
from apps.cvs.models import (
    AdditionalEntry,
    Certification,
    CV,
    CVLanguage,
    Education,
    Project,
    Reference,
    Skill,
    WorkExperience,
)
from apps.cvs.services import dashboard_context, duplicate_cv, sync_profile_to_cv
from apps.cvs.presentation import cv_label, cv_language_name
from apps.core.models import UserActivity

from .base import CVTestMixin


class CVPresentationTests(SimpleTestCase):
    def test_every_supported_document_language_has_translated_labels(self):
        for language, _ in CV.Language.choices:
            with self.subTest(language=language):
                self.assertTrue(cv_label(language, "curriculum_vitae"))
                self.assertTrue(cv_label(language, "experience"))
                self.assertTrue(cv_label(language, "skills"))
                self.assertTrue(cv_language_name(language))


class CVModelTests(TestCase):
    def setUp(self):
        self.user = CVTestMixin().create_user()

    def test_defaults_and_ordering(self):
        first = CV.objects.create(owner=self.user, title="Older")
        second = CV.objects.create(owner=self.user, title="Newer")

        self.assertEqual(first.template, CV.Template.EUROPASS)
        self.assertEqual(first.language, CV.Language.EN)
        self.assertEqual(list(CV.objects.filter(owner=self.user)), [second, first])

    def test_str_and_absolute_url(self):
        cv = CV.objects.create(owner=self.user, title="Frontend — Berlin")

        self.assertEqual(str(cv), "Frontend — Berlin")
        self.assertEqual(cv.get_absolute_url(), reverse("cvs:editor", args=[cv.pk]))

    def test_completion_reflects_personal_details_and_sections(self):
        cv = CV.objects.create(owner=self.user, title="Draft")

        # The account email always counts, nothing else is filled in yet.
        self.assertEqual(cv.completion, 5)
        self.assertIn("Your name", cv.missing_items)
        self.assertEqual(cv.status_label, "Just started")
        self.assertFalse(cv.is_ready)

        cv.first_name = "Ada"
        cv.last_name = "Lovelace"
        cv.phone = "+49 30 1234"
        cv.address = "Alexanderplatz 1\n10178 Berlin\nGermany"
        cv.target_role = "Backend Developer"
        cv.summary = "Ten years of Python."
        cv.save()

        WorkExperience.objects.create(
            cv=cv, company="Acme", designation="Developer", start_date=date(2020, 1, 1)
        )
        Education.objects.create(
            cv=cv,
            degree="BSc Computer Science",
            institution="TU Berlin",
            start_date=date(2014, 9, 1),
            end_date=date(2018, 7, 1),
        )
        Skill.objects.create(cv=cv, name="Python")

        self.assertEqual(cv.completion, 95)
        self.assertTrue(cv.is_ready)
        self.assertEqual(cv.missing_items, ["Photo"])

        cv.photo = "cv_photos/me.png"
        cv.save()

        self.assertEqual(cv.completion, 100)
        self.assertTrue(cv.is_ready)
        self.assertEqual(cv.missing_items, [])
        self.assertEqual(cv.status_label, "Ready to send")

    def test_completion_partial_score(self):
        self.user.first_name = "Ada"
        self.user.last_name = "Lovelace"
        self.user.phone = "+49 1"
        self.user.save()
        cv = CV.objects.create(owner=self.user, title="Partial", target_role="Dev")

        # email 5 + owner name 10 + owner phone 10 + target role 15
        self.assertEqual(cv.completion, 40)
        self.assertEqual(cv.status_label, "In progress")


class CVServiceTests(CVTestMixin, TestCase):
    def test_duplicate_copies_fields_and_numbers_suffixes(self):
        user = self.create_user()
        original = CV.objects.create(
            owner=user,
            title="Developer",
            target_role="Frontend",
            summary="Hello",
            template=CV.Template.MODERN,
            language=CV.Language.DE,
            primary_color="#224466",
            accent_color="#CCAA00",
            font_family=CV.FontFamily.GEORGIA,
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            phone="+49 1",
            address="Berlin",
        )
        WorkExperience.objects.create(
            cv=original, company="Acme", designation="Developer", start_date=date(2020, 1, 1)
        )
        Skill.objects.create(cv=original, name="Python")

        first = duplicate_cv(original)
        self.assertNotEqual(first.pk, original.pk)
        self.assertEqual(first.title, "Developer (copy)")
        self.assertEqual(first.target_role, "Frontend")
        self.assertEqual(first.summary, "Hello")
        self.assertEqual(first.template, CV.Template.MODERN)
        self.assertEqual(first.language, CV.Language.DE)
        self.assertEqual(first.primary_color, "#224466")
        self.assertEqual(first.accent_color, "#CCAA00")
        self.assertEqual(first.font_family, CV.FontFamily.GEORGIA)
        self.assertEqual(first.owner, user)
        self.assertEqual(first.display_name, "Ada Lovelace")
        self.assertEqual(first.address, "Berlin")
        self.assertEqual(first.experiences.count(), 1)
        self.assertEqual(first.skills.count(), 1)

        second = duplicate_cv(original)
        self.assertEqual(second.title, "Developer (copy 2)")

        third = duplicate_cv(first)
        self.assertEqual(third.title, "Developer (copy 3)")
        self.assertEqual(CV.objects.filter(owner=user).count(), 4)

    def test_duplicate_truncates_long_titles(self):
        user = self.create_user()
        original = CV.objects.create(owner=user, title="x" * 120)

        clone = duplicate_cv(original)

        self.assertLessEqual(len(clone.title), 120)
        self.assertTrue(clone.title.endswith(" (copy)"))

    def test_dashboard_context_counts(self):
        user = self.create_user(first_name="Ada", last_name="Lovelace")
        CV.objects.create(owner=user, title="One", target_role="Dev", summary="x")
        CV.objects.create(owner=user, title="Two")

        other = self.create_user(email="other@example.com")
        CV.objects.create(owner=other, title="Not mine")

        context = dashboard_context(user)

        self.assertEqual(context["cv_total"], 2)
        self.assertEqual(context["cv_updated_week"], 2)
        self.assertEqual(context["cv_max"], 50)
        self.assertEqual(len(context["recent_cvs"]), 2)
        self.assertEqual({cv.title for cv in context["recent_cvs"]}, {"One", "Two"})


class CVAnonymousTests(CVTestMixin, TestCase):
    def test_anonymous_is_redirected_to_login(self):
        cv = self.create_cv(owner=self.create_user(email="other@example.com"))

        for url in (
            reverse("cvs:list"),
            reverse("cvs:create"),
            reverse("cvs:editor", args=[cv.pk]),
            reverse("cvs:delete", args=[cv.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])

        response = self.client.post(reverse("cvs:duplicate", args=[cv.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])


class CVCreateTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)

    def test_page_renders(self):
        response = self.client.get(reverse("cvs:create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Start a new CV")

    def test_post_assigns_owner_and_redirects(self):
        response = self.client.post(
            reverse("cvs:create"),
            {
                "title": "My CV",
                "target_role": "Designer",
                "template": "modern",
                "language": "de",
            },
        )

        cv = CV.objects.get(owner=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], cv.get_absolute_url())
        self.assertEqual(cv.title, "My CV")
        self.assertEqual(cv.target_role, "Designer")
        self.assertEqual(cv.template, CV.Template.MODERN)
        self.assertEqual(cv.language, CV.Language.DE)

    def test_blank_title_falls_back(self):
        self.client.post(
            reverse("cvs:create"),
            {"title": "   ", "template": "europass", "language": "en"},
        )

        self.assertEqual(CV.objects.get(owner=self.user).title, "Untitled CV")

    def test_invalid_rerenders_form(self):
        response = self.client.post(
            reverse("cvs:create"), {"template": "nope", "language": "zz"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(CV.objects.filter(owner=self.user).exists())

    def test_htmx_success_sends_redirect_header(self):
        response = self.client.post(
            reverse("cvs:create"),
            {"title": "HTMX CV", "template": "europass", "language": "en"},
            **self.htmx_headers(),
        )

        cv = CV.objects.get(owner=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["HX-Redirect"], cv.get_absolute_url())

    def test_htmx_invalid_returns_partial(self):
        response = self.client.post(
            reverse("cvs:create"),
            {"template": "bad", "language": "zz"},
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/create_form.html")
        self.assertContains(response, "create-card")

    @override_settings(CV_MAX_PER_USER=1)
    def test_blocked_at_limit(self):
        CV.objects.create(owner=self.user, title="Only one")

        response = self.client.post(
            reverse("cvs:create"), {"title": "Second", "language": "en"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("cvs:list"))
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)

    @override_settings(CV_MAX_PER_USER=1)
    def test_blocked_at_limit_htmx_redirects(self):
        CV.objects.create(owner=self.user, title="Only one")

        response = self.client.post(
            reverse("cvs:create"), {"title": "Second", "language": "en"}, **self.htmx_headers()
        )

        self.assertEqual(response["HX-Redirect"], reverse("cvs:list"))
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)


class CVListTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)

    def test_only_own_cvs(self):
        CV.objects.create(owner=self.user, title="Mine")
        CV.objects.create(owner=self.create_user(email="other@example.com"), title="Theirs")

        response = self.client.get(reverse("cvs:list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([cv.title for cv in response.context["cvs"]], ["Mine"])
        self.assertEqual(response.context["total"], 1)

    def test_search_filters(self):
        CV.objects.create(owner=self.user, title="Frontend Developer")
        CV.objects.create(owner=self.user, title="Chef", target_role="Kitchen")

        response = self.client.get(reverse("cvs:list"), {"q": "frontend"})

        self.assertEqual(
            [cv.title for cv in response.context["cvs"]], ["Frontend Developer"]
        )

    def test_sort_by_title(self):
        CV.objects.create(owner=self.user, title="Beta")
        CV.objects.create(owner=self.user, title="Alpha")

        response = self.client.get(reverse("cvs:list"), {"sort": "title"})

        self.assertEqual([cv.title for cv in response.context["cvs"]], ["Alpha", "Beta"])

    def test_htmx_returns_partial(self):
        CV.objects.create(owner=self.user, title="Mine")

        response = self.client.get(reverse("cvs:list"), **self.htmx_headers())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/results.html")

    def test_empty_state(self):
        response = self.client.get(reverse("cvs:list"))

        self.assertContains(response, "Your CV library is empty")


class CVEditorTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = CV.objects.create(owner=self.user, title="Draft")

    def test_get_renders_editor(self):
        response = self.client.get(reverse("cvs:editor", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cv-preview")

    def test_post_updates_cv(self):
        response = self.client.post(
            reverse("cvs:editor", args=[self.cv.pk]),
            {
                "title": "Final",
                "target_role": "Analyst",
                "summary": "Data person.",
                "template": "minimal",
                "language": "fr",
            },
        )

        self.cv.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cv.title, "Final")
        self.assertEqual(self.cv.target_role, "Analyst")
        self.assertEqual(self.cv.summary, "Data person.")
        self.assertEqual(self.cv.template, CV.Template.MINIMAL)
        self.assertEqual(self.cv.language, CV.Language.FR)
        self.assertEqual(self.cv.primary_color, "#003399")
        self.assertEqual(self.cv.accent_color, "#FFCC00")
        self.assertEqual(self.cv.font_family, CV.FontFamily.INTER)

    def test_post_updates_custom_appearance(self):
        response = self.client.post(
            reverse("cvs:editor", args=[self.cv.pk]),
            {
                "title": "Styled",
                "target_role": "Designer",
                "summary": "",
                "template": "modern",
                "language": "fr",
                "primary_color": "#123456",
                "accent_color": "#ABCDEF",
                "font_family": "verdana",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.cv.refresh_from_db()
        self.assertEqual(self.cv.primary_color, "#123456")
        self.assertEqual(self.cv.accent_color, "#ABCDEF")
        self.assertEqual(self.cv.font_family, CV.FontFamily.VERDANA)

    def test_invalid_post_keeps_data(self):
        response = self.client.post(
            reverse("cvs:editor", args=[self.cv.pk]), {"template": "bad"}
        )

        self.cv.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.cv.title, "Draft")
        self.assertTrue(response.context["form"].errors)

    def test_other_users_cv_is_404(self):
        other = CV.objects.create(
            owner=self.create_user(email="other@example.com"), title="Theirs"
        )

        response = self.client.get(reverse("cvs:editor", args=[other.pk]))

        self.assertEqual(response.status_code, 404)


class CVDeleteTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = CV.objects.create(owner=self.user, title="Bye")

    def test_confirm_page_does_not_delete(self):
        response = self.client.get(reverse("cvs:delete", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bye")
        self.assertTrue(CV.objects.filter(pk=self.cv.pk).exists())

    def test_post_deletes_and_redirects(self):
        response = self.client.post(reverse("cvs:delete", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("cvs:list"))
        self.assertFalse(CV.objects.filter(pk=self.cv.pk).exists())

    def test_htmx_post_sends_redirect_header(self):
        response = self.client.post(
            reverse("cvs:delete", args=[self.cv.pk]), **self.htmx_headers()
        )

        self.assertEqual(response["HX-Redirect"], reverse("cvs:list"))
        self.assertFalse(CV.objects.filter(pk=self.cv.pk).exists())

    def test_other_users_cv_is_404(self):
        other = CV.objects.create(
            owner=self.create_user(email="other@example.com"), title="Theirs"
        )

        self.assertEqual(
            self.client.get(reverse("cvs:delete", args=[other.pk])).status_code, 404
        )
        self.assertEqual(
            self.client.post(reverse("cvs:delete", args=[other.pk])).status_code, 404
        )
        self.assertTrue(CV.objects.filter(pk=other.pk).exists())


class CVDuplicateTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = CV.objects.create(owner=self.user, title="Original", target_role="Dev")

    def test_post_creates_copy(self):
        response = self.client.post(reverse("cvs:duplicate", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("cvs:list"))
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 2)

        copy = CV.objects.exclude(pk=self.cv.pk).get()
        self.assertEqual(copy.title, "Original (copy)")
        self.assertEqual(copy.target_role, "Dev")

    def test_get_not_allowed(self):
        response = self.client.get(reverse("cvs:duplicate", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)

    @override_settings(CV_MAX_PER_USER=1)
    def test_blocked_at_limit(self):
        response = self.client.post(reverse("cvs:duplicate", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)

    @override_settings(CV_MAX_PER_USER=1)
    def test_blocked_at_limit_htmx_redirects(self):
        response = self.client.post(
            reverse("cvs:duplicate", args=[self.cv.pk]), **self.htmx_headers()
        )

        self.assertEqual(response["HX-Redirect"], reverse("cvs:list"))
        self.assertEqual(CV.objects.filter(owner=self.user).count(), 1)

    def test_other_users_cv_is_404(self):
        other = CV.objects.create(
            owner=self.create_user(email="other@example.com"), title="Theirs"
        )

        response = self.client.post(reverse("cvs:duplicate", args=[other.pk]))

        self.assertEqual(response.status_code, 404)


class DashboardIntegrationTests(CVTestMixin, TestCase):
    def test_dashboard_shows_cv_stats(self):
        user = self.create_user(first_name="Ada", last_name="Lovelace")
        CV.objects.create(owner=user, title="One", target_role="Dev")
        CV.objects.create(owner=user, title="Two")
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.context["cv_total"], 2)
        self.assertEqual(response.context["cv_ready"], 0)
        self.assertContains(response, "Recent CVs")
        self.assertContains(response, "One")

    def test_dashboard_empty_state(self):
        self.client.force_login(self.create_user())

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.context["cv_total"], 0)
        self.assertContains(response, "No CVs yet")


class PrintCVTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user(first_name="Ada", last_name="Lovelace")
        self.cv = self.create_cv(
            owner=self.user,
            first_name="Ada",
            last_name="Lovelace",
            target_role="Analytical Engineer",
            summary="Mathematician and computing pioneer.",
        )
        self.client.force_login(self.user)

    def test_print_view_renders_complete_cv_content(self):
        for title in ("First role", "Second role", "Third role"):
            WorkExperience.objects.create(
                cv=self.cv,
                designation=title,
                company="Analytical Engines",
                start_date=date(2020, 1, 1),
                responsibilities="Designed the system.\nPublished the results.",
            )
        Education.objects.create(
            cv=self.cv,
            degree="Mathematics",
            institution="University of London",
            start_date=date(1830, 1, 1),
            grade="Distinction",
        )
        Skill.objects.create(cv=self.cv, name="Analytical reasoning")
        CVLanguage.objects.create(cv=self.cv, name="English", level="native")
        Project.objects.create(
            cv=self.cv, title="Analytical Engine", description="A computing design."
        )
        Certification.objects.create(
            cv=self.cv, name="Mathematics award", issuer="Royal Society"
        )
        Reference.objects.create(cv=self.cv, name="Charles Babbage")
        AdditionalEntry.objects.create(
            cv=self.cv, title="Published notes", description="Notes on the engine."
        )

        response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/print.html")
        self.assertContains(response, "cv-print-sheet cv-print-europass")
        for expected in (
            "Ada Lovelace",
            "Analytical Engineer",
            "Third role",
            "Designed the system.",
            "Mathematics",
            "Analytical reasoning",
            "English",
            "Analytical Engine",
            "Mathematics award",
            "Charles Babbage",
            "Published notes",
            "Save as PDF",
        ):
            with self.subTest(expected=expected):
                self.assertContains(response, expected)
        self.assertTrue(
            UserActivity.objects.filter(
                user=self.user,
                cv=self.cv,
                event=UserActivity.Event.CV_EXPORTED,
            ).exists()
        )

    def test_print_view_uses_document_language_and_custom_appearance(self):
        self.cv.language = CV.Language.DE
        self.cv.primary_color = "#224466"
        self.cv.accent_color = "#CCAA00"
        self.cv.font_family = CV.FontFamily.GEORGIA
        self.cv.save()
        WorkExperience.objects.create(
            cv=self.cv,
            designation="Engineer",
            company="Example GmbH",
            start_date=date(2020, 1, 1),
            is_current=True,
        )

        response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cv-print-sheet cv-print-europass cv-font-georgia")
        self.assertContains(response, "--cv-primary: #224466")
        self.assertContains(response, "--cv-accent: #CCAA00")
        self.assertContains(response, "Lebenslauf")
        self.assertContains(response, "Berufserfahrung")
        self.assertContains(response, "Deutsch")
        self.assertContains(response, "Heute")

    def test_print_view_displays_measured_pdf_page_count(self):
        class FakeHTML:
            def __init__(self, *, string, base_url, media_type, url_fetcher):
                self.string = string

            def render(self):
                return type("FakeDocument", (), {"pages": [object(), object()]})()

        with patch(
            "apps.cvs.views._weasyprint_components",
            return_value=(FakeHTML, lambda url: {"url": url}),
        ):
            response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pdf_page_count"], 2)
        self.assertContains(response, "Measured generated PDF:")
        self.assertContains(response, "2 A4 pages.")

    def test_profile_additional_categories_import_as_distinct_cv_sections(self):
        profile = MasterProfile.objects.create(user=self.user)
        entries = {
            ProfileAdditionalEntry.Category.PUBLICATION: "Research paper",
            ProfileAdditionalEntry.Category.CONFERENCE: "Data conference",
            ProfileAdditionalEntry.Category.COURSE: "Statistics course",
            ProfileAdditionalEntry.Category.VOLUNTEERING: "Community mentor",
            ProfileAdditionalEntry.Category.MEMBERSHIP: "Data society",
            ProfileAdditionalEntry.Category.HONOUR: "Research prize",
        }
        for category, title in entries.items():
            ProfileAdditionalEntry.objects.create(
                profile=profile,
                category=category,
                title=title,
                description=f"Details for {title}.",
            )

        sync_profile_to_cv(profile, self.cv)

        imported = {
            item.title: item.category for item in self.cv.additional.all()
        }
        self.assertEqual(imported, {title: category for category, title in entries.items()})

        response = self.client.get(reverse("cvs:print", args=[self.cv.pk]))
        for heading in (
            "Publication",
            "Conference",
            "Course",
            "Volunteering",
            "Professional membership",
            "Honour / award",
        ):
            with self.subTest(heading=heading):
                self.assertContains(response, f"<h2>{heading}</h2>", html=True)
        for title in entries.values():
            with self.subTest(title=title):
                self.assertContains(response, title)

        rendered = {}

        class FakeHTML:
            def __init__(self, *, string, base_url, media_type, url_fetcher):
                rendered["html"] = string

            def write_pdf(self):
                return b"%PDF-1.7 test"

        with patch(
            "apps.cvs.views._weasyprint_components",
            return_value=(FakeHTML, lambda url: {"url": url}),
        ):
            pdf_response = self.client.get(reverse("cvs:pdf", args=[self.cv.pk]))

        self.assertEqual(pdf_response.status_code, 200)
        for heading in (
            "Publication",
            "Conference",
            "Course",
            "Volunteering",
            "Professional membership",
            "Honour / award",
        ):
            with self.subTest(pdf_heading=heading):
                self.assertIn(f"<h2>{heading}</h2>", rendered["html"])

        legacy_cv = self.create_cv(owner=self.user, title="Legacy CV")
        AdditionalEntry.objects.create(
            cv=legacy_cv,
            category=AdditionalEntry.Category.ACHIEVEMENT,
            title="Research paper",
            description="Details for Research paper.",
        )
        manual_entry = AdditionalEntry.objects.create(
            cv=legacy_cv,
            category=AdditionalEntry.Category.ACHIEVEMENT,
            title="Manual achievement",
            description="Hand-authored content.",
        )
        sync_profile_to_cv(profile, legacy_cv)

        self.assertEqual(
            legacy_cv.additional.get(title="Research paper").category,
            AdditionalEntry.Category.PUBLICATION,
        )
        manual_entry.refresh_from_db()
        self.assertEqual(
            manual_entry.category, AdditionalEntry.Category.ACHIEVEMENT
        )
        self.assertEqual(manual_entry.description, "Hand-authored content.")

    def test_print_view_is_private_to_cv_owner(self):
        other_cv = self.create_cv(owner=self.create_user("other@example.com"))

        response = self.client.get(reverse("cvs:print", args=[other_cv.pk]))

        self.assertEqual(response.status_code, 404)

    @patch("apps.cvs.views._weasyprint_components", return_value=None)
    def test_pdf_download_reports_unavailable_renderer(self, _renderer):
        response = self.client.get(reverse("cvs:pdf", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "Use Print / Save as PDF instead.", status_code=503)

    def test_pdf_download_returns_attachment(self):
        class FakeHTML:
            def __init__(self, *, string, base_url, media_type, url_fetcher):
                self.string = string
                self.base_url = base_url
                self.media_type = media_type
                self.url_fetcher = url_fetcher

            def write_pdf(self):
                return b"%PDF-1.7 test"

        with patch(
            "apps.cvs.views._weasyprint_components",
            return_value=(FakeHTML, lambda url: {"url": url}),
        ):
            response = self.client.get(reverse("cvs:pdf", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"], 'attachment; filename="my-cv.pdf"'
        )
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response.content, b"%PDF-1.7 test")
        self.assertTrue(
            UserActivity.objects.filter(
                user=self.user,
                cv=self.cv,
                event=UserActivity.Event.CV_EXPORTED,
            ).exists()
        )

    def test_pdf_download_is_private_to_cv_owner(self):
        other_cv = self.create_cv(owner=self.create_user("other@example.com"))

        response = self.client.get(reverse("cvs:pdf", args=[other_cv.pk]))

        self.assertEqual(response.status_code, 404)
