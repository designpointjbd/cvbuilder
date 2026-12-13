"""Module 3 — personal details and repeatable Europass sections."""

from __future__ import annotations

import base64
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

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
from apps.cvs.sections import SECTIONS

from .base import CVTestMixin

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

PAYLOADS = {
    "experience": {
        "designation": "Frontend Developer",
        "company": "Acme GmbH",
        "location": "Berlin, Germany",
        "start_date": "2020-01-01",
        "end_date": "2022-06-30",
        "responsibilities": "Built the design system.\nCut page load time by 40%.",
    },
    "education": {
        "degree": "BSc Computer Science",
        "institution": "TU Berlin",
        "location": "Berlin",
        "start_date": "2014-09-01",
        "end_date": "2018-07-01",
        "grade": "GPA 3.8",
    },
    "skills": {"name": "Python", "category": "technical", "level": "advanced"},
    "languages": {"name": "English", "level": "c1", "certificate": "IELTS 7.5"},
    "projects": {
        "title": "CV Builder",
        "description": "A Europass CV builder built with Django and HTMX.",
        "url": "https://example.com/cv-builder",
        "start_date": "2024-01-01",
        "end_date": "2024-06-01",
    },
    "certifications": {
        "name": "AWS Certified Developer",
        "issuer": "Amazon Web Services",
        "issue_date": "2023-05-01",
        "url": "https://example.com/cert",
    },
    "references": {
        "name": "Jane Doe",
        "job_title": "Engineering Manager",
        "company": "Acme GmbH",
        "email": "jane@example.com",
        "phone": "+49 30 1234",
        "relationship": "Direct manager",
    },
    "additional": {
        "category": "award",
        "title": "Employee of the year",
        "description": "Awarded for leading the platform migration.",
    },
}


class PersonalDetailsTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user(
            first_name="Ada", last_name="Lovelace", phone="+49 30 111"
        )
        self.cv = self.create_cv(owner=self.user, email="ada@example.com")
        self.client.force_login(self.user)

    def test_editor_shows_personal_card(self):
        response = self.client.get(reverse("cvs:editor", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="section-personal"')
        self.assertContains(response, "Personal details")

    def test_update_plain_post(self):
        response = self.client.post(
            reverse("cvs:personal", args=[self.cv.pk]),
            {
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
                "phone": "+1 555 0100",
                "address": "1 Navy Yard\nArlington, VA",
            },
        )

        self.cv.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cv.first_name, "Grace")
        self.assertEqual(self.cv.contact_email, "grace@example.com")
        self.assertEqual(self.cv.address_lines, ["1 Navy Yard", "Arlington, VA"])

    def test_update_htmx_returns_card_with_trigger(self):
        response = self.client.post(
            reverse("cvs:personal", args=[self.cv.pk]),
            {
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
                "phone": "",
                "address": "",
            },
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/personal.html")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")
        self.assertContains(response, "Grace")

    def test_invalid_email_rerenders(self):
        self.cv.first_name = "Ada"
        self.cv.last_name = "Lovelace"
        self.cv.save()

        response = self.client.post(
            reverse("cvs:personal", args=[self.cv.pk]),
            {"first_name": "Grace", "last_name": "Hopper", "email": "not-an-email"},
            **self.htmx_headers(),
        )

        self.cv.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["personal_form"].errors)
        self.assertEqual(self.cv.first_name, "Ada")
        self.assertEqual(self.cv.last_name, "Lovelace")

    @override_settings(CV_PHOTO_MAX_UPLOAD_SIZE=10)
    def test_photo_size_is_validated(self):
        photo = SimpleUploadedFile("me.png", PNG_1PX, content_type="image/png")

        response = self.client.post(
            reverse("cvs:personal", args=[self.cv.pk]),
            {
                "first_name": "Ada",
                "last_name": "Lovelace",
                "email": "ada@example.com",
                "photo": photo,
            },
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["personal_form"].errors)

    def test_get_redirects_to_editor_anchor(self):
        response = self.client.get(reverse("cvs:personal", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertIn("#section-personal", response["Location"])

    def test_other_users_cv_is_404(self):
        other = self.create_cv(owner=self.create_user(email="other@example.com"))

        self.assertEqual(
            self.client.post(
                reverse("cvs:personal", args=[other.pk]), {"first_name": "X"}
            ).status_code,
            404,
        )

    def test_create_prefills_from_account(self):
        response = self.client.post(
            reverse("cvs:create"),
            {"title": "Prefilled", "template": "europass", "language": "en"},
        )

        self.assertEqual(response.status_code, 302)
        created = CV.objects.get(owner=self.user, title="Prefilled")
        self.assertEqual(created.first_name, "Ada")
        self.assertEqual(created.last_name, "Lovelace")
        self.assertEqual(created.email, self.user.email)
        self.assertEqual(created.phone, "+49 30 111")


class SectionTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.cv = self.create_cv(owner=self.user, title="Sections CV")
        self.client.force_login(self.user)

    # -- editor ------------------------------------------------------------
    def test_editor_renders_every_section(self):
        response = self.client.get(reverse("cvs:editor", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        for spec in SECTIONS.values():
            with self.subTest(section=spec.slug):
                self.assertContains(response, f'id="section-{spec.slug}"')
                self.assertContains(response, escape(spec.title))
        self.assertContains(response, 'id="cv-preview"')

    def test_editor_lists_existing_entries(self):
        WorkExperience.objects.create(
            cv=self.cv,
            designation="Frontend Developer",
            company="Acme GmbH",
            start_date=date(2020, 1, 1),
        )
        Skill.objects.create(cv=self.cv, name="Python")

        response = self.client.get(reverse("cvs:editor", args=[self.cv.pk]))

        self.assertContains(response, "Frontend Developer")
        self.assertContains(response, "Python")

    # -- create ------------------------------------------------------------
    def test_add_every_section_plain_post(self):
        for slug, payload in PAYLOADS.items():
            with self.subTest(section=slug):
                response = self.client.post(
                    reverse("cvs:section_add", args=[self.cv.pk, slug]), payload
                )
                self.assertEqual(response.status_code, 302)
                self.assertIn(f"#section-{slug}", response["Location"])
                self.assertEqual(SECTIONS[slug].model.objects.filter(cv=self.cv).count(), 1)

    def test_add_htmx_swaps_section_card(self):
        response = self.client.post(
            reverse("cvs:section_add", args=[self.cv.pk, "skills"]),
            PAYLOADS["skills"],
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/section.html")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")
        self.assertContains(response, 'id="section-skills"')
        self.assertContains(response, "Python")

    def test_invalid_add_returns_form_with_errors(self):
        response = self.client.post(
            reverse("cvs:section_add", args=[self.cv.pk, "experience"]),
            {"designation": "", "company": ""},
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(WorkExperience.objects.filter(cv=self.cv).exists())

    def test_standalone_form_page_without_js(self):
        response = self.client.get(reverse("cvs:section_add", args=[self.cv.pk, "experience"]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/section_form.html")
        self.assertContains(response, "Add experience")
        self.assertContains(response, 'id="id_designation"')

    def test_unknown_section_is_404(self):
        response = self.client.get(reverse("cvs:section_add", args=[self.cv.pk, "hobbies"]))

        self.assertEqual(response.status_code, 404)

    # -- update ------------------------------------------------------------
    def test_edit_updates_entry(self):
        item = WorkExperience.objects.create(
            cv=self.cv,
            designation="Junior Developer",
            company="Acme",
            start_date=date(2019, 1, 1),
        )
        payload = dict(PAYLOADS["experience"], designation="Senior Developer")

        response = self.client.post(
            reverse("cvs:section_edit", args=[self.cv.pk, "experience", item.pk]), payload
        )

        item.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(item.designation, "Senior Developer")
        self.assertEqual(item.responsibilities.count("\n"), 1)

    def test_edit_htmx_returns_updated_card(self):
        item = Skill.objects.create(cv=self.cv, name="Java")

        response = self.client.post(
            reverse("cvs:section_edit", args=[self.cv.pk, "skills", item.pk]),
            {"name": "Python", "category": "technical", "level": "expert"},
            **self.htmx_headers(),
        )

        item.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(item.name, "Python")
        self.assertContains(response, "Python")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")

    def test_edit_form_htmx_returns_body(self):
        item = Skill.objects.create(cv=self.cv, name="Java")

        response = self.client.get(
            reverse("cvs:section_edit", args=[self.cv.pk, "skills", item.pk]),
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/section_body.html")
        self.assertContains(response, 'value="Java"')

    def test_builder_edit_form_autosaves_and_refreshes_preview(self):
        item = Skill.objects.create(cv=self.cv, name="Java")
        url = reverse("cvs:section_edit", args=[self.cv.pk, "skills", item.pk])

        form_response = self.client.get(
            url, {"builder": "1"}, **self.htmx_headers()
        )
        self.assertContains(form_response, "data-section-autosave")

        response = self.client.post(
            f"{url}?builder=1",
            {"name": "Python", "category": "technical", "level": "advanced"},
            **self.htmx_headers(),
        )

        item.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(item.name, "Python")
        self.assertTemplateUsed(response, "cvs/partials/section_body.html")
        self.assertEqual(response["X-Builder-Autosave"], "saved")
        self.assertEqual(response["HX-Trigger-After-Settle"], "cv-updated")
        self.assertContains(response, "data-section-autosave")
        self.assertContains(response, "Python")

    def test_builder_autosave_keeps_invalid_entry_unsaved(self):
        item = WorkExperience.objects.create(
            cv=self.cv,
            designation="Developer",
            company="Acme",
            start_date=date(2020, 1, 1),
            end_date=date(2022, 1, 1),
        )
        url = reverse("cvs:section_edit", args=[self.cv.pk, "experience", item.pk])
        payload = dict(
            PAYLOADS["experience"],
            start_date="2024-01-01",
            end_date="2023-01-01",
        )

        response = self.client.post(
            f"{url}?builder=1", payload, **self.htmx_headers()
        )

        item.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(item.designation, "Developer")
        self.assertEqual(item.start_date, date(2020, 1, 1))
        self.assertEqual(response["X-Builder-Autosave"], "invalid")
        self.assertTrue(response.context["form"].errors)

    # -- delete ------------------------------------------------------------
    def test_delete_removes_entry(self):
        item = Education.objects.create(
            cv=self.cv,
            degree="BSc",
            institution="TU Berlin",
            start_date=date(2014, 9, 1),
        )

        response = self.client.post(
            reverse("cvs:section_delete", args=[self.cv.pk, "education", item.pk])
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Education.objects.filter(pk=item.pk).exists())

    def test_delete_htmx_returns_card(self):
        item = Certification.objects.create(
            cv=self.cv, name="AWS", issuer="Amazon"
        )

        response = self.client.post(
            reverse("cvs:section_delete", args=[self.cv.pk, "certifications", item.pk]),
            **self.htmx_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/section.html")
        self.assertFalse(Certification.objects.filter(pk=item.pk).exists())

    def test_delete_requires_post(self):
        item = Skill.objects.create(cv=self.cv, name="Python")

        response = self.client.get(
            reverse("cvs:section_delete", args=[self.cv.pk, "skills", item.pk])
        )

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Skill.objects.filter(pk=item.pk).exists())

    # -- refresh / cancel --------------------------------------------------
    def test_section_view_returns_card(self):
        response = self.client.get(reverse("cvs:section", args=[self.cv.pk, "projects"]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/section.html")
        self.assertContains(response, 'id="section-projects"')

    def test_anonymous_cannot_use_sections(self):
        response = self.client.get(
            reverse("cvs:section_add", args=[self.cv.pk, "skills"])
        )

        # force_login happened in setUp, so use a fresh client instead.
        from django.test import Client

        anonymous = Client().get(reverse("cvs:section_add", args=[self.cv.pk, "skills"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn(reverse("accounts:login"), anonymous["Location"])


class SectionOwnershipTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.cv = self.create_cv(owner=self.user)
        self.other_cv = self.create_cv(
            owner=self.create_user(email="other@example.com"), title="Theirs"
        )
        self.foreign_item = WorkExperience.objects.create(
            cv=self.other_cv,
            designation="Secret role",
            company="Other Co",
            start_date=date(2021, 1, 1),
        )
        self.client.force_login(self.user)

    def test_add_to_other_users_cv_is_404(self):
        response = self.client.post(
            reverse("cvs:section_add", args=[self.other_cv.pk, "skills"]),
            PAYLOADS["skills"],
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Skill.objects.filter(cv=self.other_cv).exists())

    def test_edit_other_users_item_is_404(self):
        response = self.client.post(
            reverse(
                "cvs:section_edit",
                args=[self.cv.pk, "experience", self.foreign_item.pk],
            ),
            PAYLOADS["experience"],
        )

        self.assertEqual(response.status_code, 404)
        self.foreign_item.refresh_from_db()
        self.assertEqual(self.foreign_item.designation, "Secret role")

    def test_delete_other_users_item_is_404(self):
        response = self.client.post(
            reverse(
                "cvs:section_delete",
                args=[self.cv.pk, "experience", self.foreign_item.pk],
            )
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(WorkExperience.objects.filter(pk=self.foreign_item.pk).exists())

    def test_section_view_other_users_cv_is_404(self):
        response = self.client.get(
            reverse("cvs:section", args=[self.other_cv.pk, "experience"])
        )

        self.assertEqual(response.status_code, 404)


class PreviewTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.cv = self.create_cv(
            owner=self.user,
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            phone="+49 30 1",
            address="Berlin",
            summary="Backend engineer.",
        )
        self.client.force_login(self.user)

    def test_preview_reflects_entries(self):
        WorkExperience.objects.create(
            cv=self.cv,
            designation="Backend Developer",
            company="Acme",
            start_date=date(2020, 1, 1),
        )
        Education.objects.create(
            cv=self.cv,
            degree="MSc Informatics",
            institution="TU Berlin",
            start_date=date(2018, 9, 1),
        )
        Skill.objects.create(cv=self.cv, name="Django")
        CVLanguage.objects.create(cv=self.cv, name="German", level="c1")
        Project.objects.create(cv=self.cv, title="Atlas", description="Maps.")
        Reference.objects.create(cv=self.cv, name="Jane Doe")
        Certification.objects.create(cv=self.cv, name="AWS", issuer="Amazon")
        AdditionalEntry.objects.create(cv=self.cv, title="Hackathon winner")

        response = self.client.get(reverse("cvs:preview", args=[self.cv.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "cvs/partials/preview.html")
        for expected in [
            "Ada Lovelace",
            "ada@example.com",
            "Backend Developer",
            "Acme",
            "MSc Informatics",
            "Django",
            "German",
            "Atlas",
        ]:
            with self.subTest(expected=expected):
                self.assertContains(response, expected)

    def test_preview_of_other_users_cv_is_404(self):
        other = self.create_cv(owner=self.create_user(email="other@example.com"))

        response = self.client.get(reverse("cvs:preview", args=[other.pk]))

        self.assertEqual(response.status_code, 404)
