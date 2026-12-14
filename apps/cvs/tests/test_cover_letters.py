from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.ai import AIServiceError
from apps.billing.models import Subscription, SubscriptionPlan
from apps.core.models import AISettings
from apps.cvs.ai import (
    cv_context,
    generate_cover_letter_sections,
    proofread_cover_letter_sections,
)
from apps.cvs.models import CV, CoverLetter, Skill

from .base import CVTestMixin


class CoverLetterWorkflowTests(CVTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.client.force_login(self.user)
        self.cv = self.create_cv(
            owner=self.user,
            title="Data analyst CV",
            target_role="Data analyst",
            summary="Python and SQL analyst.",
        )

    def create_letter(self, **overrides):
        data = {
            "owner": self.user,
            "cv": self.cv,
            "title": "Analyst application",
            "application_name": "Acme · Analyst",
            "employer": "Acme",
            "position": "Data analyst",
            "letter_date": timezone.localdate(),
            "language": CV.Language.EN,
            "template": "classic",
            "vacancy_text": "Seeking Python, SQL, and cloud analytics skills.",
            "motivation": "I am interested in the role.",
            "skills_evidence": "I have used Python and SQL.",
            "employer_fit": "I value the team's analytical work.",
            "status": "draft",
        }
        data.update(overrides)
        return CoverLetter.objects.create(**data)

    def test_create_saves_letter_separately_and_extracts_vacancy_keywords(self):
        response = self.client.post(
            reverse("cvs:cover_letter_new"),
            {
                "title": "Analyst application",
                "application_name": "Acme · Analyst",
                "cv": self.cv.pk,
                "employer": "Acme",
                "position": "Data analyst",
                "letter_date": timezone.localdate().isoformat(),
                "language": "en",
                "template": "classic",
                "vacancy_text": "Seeking Python, SQL, and cloud analytics skills.",
                "motivation": "I am interested in the role.",
                "skills_evidence": "I have used Python and SQL.",
                "employer_fit": "I value the team's analytical work.",
                "status": "draft",
            },
        )

        self.assertEqual(response.status_code, 302)
        letter = CoverLetter.objects.get(owner=self.user)
        self.assertEqual(letter.cv, self.cv)
        self.assertIn("python", letter.keywords)
        self.assertIn("analytics", letter.keywords)
        self.assertEqual(letter.status, CoverLetter.Status.DRAFT)
        self.assertEqual(self.cv.summary, "Python and SQL analyst.")

    def test_cannot_link_someone_elses_cv_or_open_their_letter(self):
        other_user = self.create_user(email="other@example.com")
        other_cv = self.create_cv(owner=other_user, title="Private CV")

        response = self.client.post(
            reverse("cvs:cover_letter_new"),
            {"cv": other_cv.pk, "vacancy_text": "Python developer"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(CoverLetter.objects.filter(owner=self.user).exists())

        other_letter = self.create_letter(owner=other_user, cv=other_cv)
        response = self.client.get(
            reverse("cvs:cover_letter_edit", args=[other_letter.pk])
        )
        self.assertEqual(response.status_code, 404)
        response = self.client.get(
            reverse("cvs:cover_letter_pdf", args=[other_letter.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_invalid_cv_query_parameter_is_ignored(self):
        response = self.client.get(
            reverse("cvs:cover_letter_new"),
            {"cv": "not-an-id"},
        )

        self.assertEqual(response.status_code, 200)

    def test_duplicate_creates_separate_draft_version_for_same_application(self):
        original = self.create_letter(status=CoverLetter.Status.READY)

        response = self.client.post(
            reverse("cvs:cover_letter_duplicate", args=[original.pk])
        )

        duplicate = CoverLetter.objects.exclude(pk=original.pk).get()
        self.assertRedirects(
            response,
            reverse("cvs:cover_letter_edit", args=[duplicate.pk]),
        )
        self.assertEqual(duplicate.application_name, original.application_name)
        self.assertIn("version 2", duplicate.title)
        self.assertEqual(duplicate.status, CoverLetter.Status.DRAFT)
        self.assertEqual(duplicate.motivation, original.motivation)
        library = self.client.get(reverse("cvs:cover_letter_list"))
        self.assertEqual(library.status_code, 200)
        self.assertContains(library, "2 versions")

    def test_duplicate_of_unlabelled_letter_creates_a_version_group(self):
        original = self.create_letter(application_name="")

        self.client.post(reverse("cvs:cover_letter_duplicate", args=[original.pk]))

        original.refresh_from_db()
        duplicate = CoverLetter.objects.exclude(pk=original.pk).get()
        self.assertEqual(original.application_name, original.title)
        self.assertEqual(duplicate.application_name, original.application_name)
        self.assertIn("version 2", duplicate.title)

    def test_ready_status_requires_all_three_structured_sections(self):
        letter = self.create_letter()

        response = self.client.post(
            reverse("cvs:cover_letter_edit", args=[letter.pk]),
            {
                "title": letter.title,
                "application_name": letter.application_name,
                "cv": self.cv.pk,
                "employer": letter.employer,
                "position": letter.position,
                "letter_date": letter.letter_date.isoformat(),
                "subject": "",
                "language": "en",
                "template": "classic",
                "status": "ready",
                "motivation": "Motivation.",
                "skills_evidence": "",
                "employer_fit": "Employer fit.",
                "vacancy_text": letter.vacancy_text,
                "vacancy_reference": "",
                "vacancy_url": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Complete this section before marking the letter ready.")
        letter.refresh_from_db()
        self.assertEqual(letter.status, CoverLetter.Status.DRAFT)

    def test_print_preview_uses_selected_language_and_letter_template(self):
        letter = self.create_letter(
            language=CV.Language.FR,
            template=CoverLetter.Template.MODERN,
        )

        response = self.client.get(
            reverse("cvs:cover_letter_print", args=[letter.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'lang="fr"')
        self.assertContains(response, "Madame, Monsieur,")
        self.assertContains(response, "Je vous prie d’agréer")
        self.assertContains(response, "letter-print-sheet--modern")

    @patch("apps.cvs.views._weasyprint_components", return_value=None)
    def test_pdf_route_explains_browser_print_fallback(self, _renderer):
        letter = self.create_letter()

        response = self.client.get(
            reverse("cvs:cover_letter_pdf", args=[letter.pk])
        )

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "Use Print / Save as PDF instead.", status_code=503)

    def test_pdf_route_returns_a_private_download_when_renderer_is_available(self):
        class FakeHTML:
            def __init__(self, *, string, base_url, media_type, url_fetcher):
                self.string = string

            def write_pdf(self):
                return b"%PDF-1.7 cover letter"

        letter = self.create_letter()
        with patch(
            "apps.cvs.views._weasyprint_components",
            return_value=(FakeHTML, lambda url: {"url": url}),
        ):
            response = self.client.get(
                reverse("cvs:cover_letter_pdf", args=[letter.pk])
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="analyst-application.pdf"',
        )
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response.content, b"%PDF-1.7 cover letter")

    def test_editor_treats_word_count_as_advisory_not_page_fit(self):
        letter = self.create_letter(
            motivation="word " * 500,
            skills_evidence="",
            employer_fit="",
        )
        response = self.client.get(
            reverse("cvs:cover_letter_edit", args=[letter.pk])
        )
        self.assertEqual(response.context["word_count"], 500)
        self.assertContains(response, "Word count is a guide, not a page-fit test.")

        letter.motivation = "word " * 501
        letter.save(update_fields=("motivation",))
        response = self.client.get(
            reverse("cvs:cover_letter_edit", args=[letter.pk])
        )
        self.assertEqual(response.context["word_count"], 501)

    def test_print_preview_displays_measured_pdf_page_count(self):
        class FakeHTML:
            def __init__(self, *, string, base_url, media_type, url_fetcher):
                self.string = string

            def render(self):
                return type("FakeDocument", (), {"pages": [object(), object()]})()

        letter = self.create_letter()
        with patch(
            "apps.cvs.views._weasyprint_components",
            return_value=(FakeHTML, lambda url: {"url": url}),
        ):
            response = self.client.get(
                reverse("cvs:cover_letter_print", args=[letter.pk])
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pdf_page_count"], 2)
        self.assertContains(response, "Measured generated PDF:")
        self.assertContains(response, "2 A4 pages.")

    def test_proofreading_requires_premium_and_existing_ai_consent(self):
        letter = self.create_letter()
        url = reverse("cvs:cover_letter_proofread", args=[letter.pk])
        with patch("apps.cvs.views.proofread_cover_letter_sections") as proofread:
            response = self.client.post(url, {"motivation": "Draft"})

        self.assertEqual(response.status_code, 403)
        self.assertIn("Premium", response.json()["error"])
        proofread.assert_not_called()

        Subscription.objects.create(
            user=self.user,
            plan=SubscriptionPlan.objects.get(slug="premium-monthly"),
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        response = self.client.post(url, {"motivation": "Draft"})

        self.assertEqual(response.status_code, 403)
        self.assertIn("data-sharing notice", response.json()["error"])

    def test_proofreading_checks_unsaved_sections_without_saving_them(self):
        Subscription.objects.create(
            user=self.user,
            plan=SubscriptionPlan.objects.get(slug="premium-monthly"),
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        self.user.ai_mode = True
        self.user.ai_data_sharing_consent_at = timezone.now()
        self.user.save(update_fields=("ai_mode", "ai_data_sharing_consent_at"))
        config = AISettings.objects.create(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="test-key",
        )
        letter = self.create_letter(language=CV.Language.FR)
        suggestion = {
            "section": "motivation",
            "issue": "A verb tense needs correction.",
            "suggestion": "Use the past tense.",
        }

        with patch(
            "apps.cvs.views.proofread_cover_letter_sections",
            return_value=[suggestion],
        ) as proofread:
            response = self.client.post(
                reverse("cvs:cover_letter_proofread", args=[letter.pk]),
                {
                    "motivation": "I am interested in this role.",
                    "skills_evidence": "My revised evidence text.",
                    "employer_fit": "The team matches my goals.",
                    "vacancy_text": "This field is not sent for proofreading.",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"suggestions": [suggestion]})
        proofread.assert_called_once_with(
            config,
            sections={
                "motivation": "I am interested in this role.",
                "skills_evidence": "My revised evidence text.",
                "employer_fit": "The team matches my goals.",
            },
            language=CV.Language.FR,
        )
        letter.refresh_from_db()
        self.assertEqual(letter.skills_evidence, "I have used Python and SQL.")

    def test_proofreading_rejects_oversized_sections(self):
        Subscription.objects.create(
            user=self.user,
            plan=SubscriptionPlan.objects.get(slug="premium-monthly"),
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        self.user.ai_mode = True
        self.user.ai_data_sharing_consent_at = timezone.now()
        self.user.save(update_fields=("ai_mode", "ai_data_sharing_consent_at"))
        AISettings.objects.create(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="test-key",
        )
        letter = self.create_letter()

        with patch("apps.cvs.views.proofread_cover_letter_sections") as proofread:
            response = self.client.post(
                reverse("cvs:cover_letter_proofread", args=[letter.pk]),
                {"motivation": "x" * 2001},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("exceeds the editor limit", response.json()["error"])
        proofread.assert_not_called()

    def test_ai_cv_context_uses_only_visible_and_included_cv_entries(self):
        Skill.objects.create(cv=self.cv, name="Included skill")
        Skill.objects.create(cv=self.cv, name="Excluded skill", is_included=False)

        context = cv_context(self.cv)
        self.assertIn("Included skill", context)
        self.assertNotIn("Excluded skill", context)

        self.cv.hidden_sections = ["skills"]
        self.cv.save(update_fields=("hidden_sections",))
        self.assertNotIn("Included skill", cv_context(self.cv))

    def test_ai_generation_updates_saved_letter_only_after_explicit_consented_request(self):
        Subscription.objects.create(
            user=self.user,
            plan=SubscriptionPlan.objects.get(slug="premium-monthly"),
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        self.user.ai_mode = True
        self.user.ai_data_sharing_consent_at = timezone.now()
        self.user.save(update_fields=("ai_mode", "ai_data_sharing_consent_at"))
        config = AISettings.objects.create(
            enabled=True,
            api_url="https://provider.example/v1/chat/completions",
            model="test-model",
            api_key="test-key",
        )
        letter = self.create_letter(language=CV.Language.DE)
        generated = {
            "motivation": "Ich interessiere mich für die Stelle.",
            "skills_evidence": "Ich habe Erfahrung mit Python und SQL.",
            "employer_fit": "Ihre analytische Arbeit spricht mich an.",
        }

        with patch(
            "apps.cvs.views.generate_cover_letter_sections",
            return_value=generated,
        ) as generate:
            response = self.client.post(
                reverse("cvs:cover_letter_generate", args=[letter.pk])
            )

        self.assertRedirects(
            response,
            reverse("cvs:cover_letter_edit", args=[letter.pk]),
        )
        generate.assert_called_once_with(
            self.cv,
            config,
            job_description=letter.vacancy_text,
            employer=letter.employer,
            position=letter.position,
            language=CV.Language.DE,
        )
        letter.refresh_from_db()
        self.assertEqual(letter.motivation, generated["motivation"])
        self.assertEqual(letter.status, CoverLetter.Status.DRAFT)

    def test_ai_generation_requires_premium_and_existing_consent(self):
        letter = self.create_letter()
        with patch("apps.cvs.views.generate_cover_letter_sections") as generate:
            response = self.client.post(
                reverse("cvs:cover_letter_generate", args=[letter.pk])
            )

        self.assertRedirects(
            response,
            reverse("cvs:cover_letter_edit", args=[letter.pk]),
        )
        generate.assert_not_called()
        letter.refresh_from_db()
        self.assertEqual(letter.motivation, "I am interested in the role.")

    def test_structured_ai_draft_requests_the_selected_language_and_validates_json(self):
        valid_json = (
            '{"motivation":"Motivation","skills_evidence":"Evidence",'
            '"employer_fit":"Employer fit"}'
        )
        with patch("apps.cvs.ai.complete", return_value=valid_json) as complete:
            sections = generate_cover_letter_sections(
                self.cv,
                object(),
                job_description="Python and SQL",
                employer="Acme",
                position="Analyst",
                language=CV.Language.FR,
            )

        self.assertEqual(sections["motivation"], "Motivation")
        self.assertIn('"output_language": "French"', complete.call_args.kwargs["user_prompt"])

        with patch("apps.cvs.ai.complete", return_value="not JSON"):
            with self.assertRaises(AIServiceError):
                generate_cover_letter_sections(
                    self.cv,
                    object(),
                    job_description="Python and SQL",
                    employer="Acme",
                    position="Analyst",
                    language=CV.Language.FR,
                )

    def test_proofreading_returns_validated_language_specific_suggestions(self):
        result = (
            '[{"section":"motivation","issue":"Punctuation is missing.",'
            '"suggestion":"Add a comma after the opening phrase."}]'
        )
        with patch("apps.cvs.ai.complete", return_value=result) as complete:
            suggestions = proofread_cover_letter_sections(
                object(),
                sections={
                    "motivation": "Dear team I am interested.",
                    "skills_evidence": "I have analytical skills.",
                    "employer_fit": "The role fits my goals.",
                },
                language=CV.Language.DE,
            )

        self.assertEqual(suggestions[0]["section"], "motivation")
        prompt = complete.call_args.kwargs["user_prompt"]
        self.assertIn("German", prompt)
        self.assertNotIn("vacancy", prompt)
        self.assertNotIn("Acme", prompt)

    def test_proofreading_rejects_malformed_or_unsafe_suggestions(self):
        with patch("apps.cvs.ai.complete", return_value="not JSON"):
            with self.assertRaises(AIServiceError):
                proofread_cover_letter_sections(
                    object(),
                    sections={"motivation": "Draft"},
                    language=CV.Language.EN,
                )

        with patch(
            "apps.cvs.ai.complete",
            return_value='[{"section":"vacancy","issue":"Issue","suggestion":"Change"}]',
        ):
            with self.assertRaises(AIServiceError):
                proofread_cover_letter_sections(
                    object(),
                    sections={"motivation": "Draft"},
                    language=CV.Language.EN,
                )
