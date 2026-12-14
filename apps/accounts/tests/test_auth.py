from __future__ import annotations

from datetime import date
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from django.contrib.auth.tokens import default_token_generator
from apps.core.models import UserActivity
from apps.accounts.models import (
    MasterProfile,
    ProfileEducation,
    ProfileWorkExperience,
)

User = get_user_model()

PASSWORD = "S3curePass!2026"
NEW_PASSWORD = "Ev3nS3cur3r!2026"

SIGNUP_PAYLOAD = {
    "first_name": "Ana",
    "last_name": "Kovač",
    "email": "ana@example.com",
    "password1": PASSWORD,
    "password2": PASSWORD,
    "accept_terms": "on",
}


class AuthTestCase(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def create_user(self, **overrides):
        data = {"email": "user@example.com", "password": PASSWORD}
        data.update(overrides)
        return User.objects.create_user(**data)


class SignUpTests(AuthTestCase):
    def test_signup_creates_account_and_logs_in(self):
        response = self.client.post(reverse("accounts:signup"), SIGNUP_PAYLOAD)
        self.assertRedirects(response, reverse("accounts:dashboard"))

        user = User.objects.get(email="ana@example.com")
        self.assertEqual(user.first_name, "Ana")
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertTrue(
            UserActivity.objects.filter(
                user=user, event=UserActivity.Event.SIGNUP
            ).exists()
        )

    def test_signup_via_htmx_returns_redirect_header(self):
        response = self.client.post(
            reverse("accounts:signup"), SIGNUP_PAYLOAD, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["HX-Redirect"], reverse("accounts:dashboard"))
        self.assertTrue(User.objects.filter(email="ana@example.com").exists())

    def test_signup_rejects_duplicate_email(self):
        self.create_user(email="ana@example.com")
        response = self.client.post(
            reverse("accounts:signup"), {**SIGNUP_PAYLOAD, "first_name": "Other"}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertEqual(User.objects.filter(email="ana@example.com").count(), 1)

    def test_signup_errors_render_partial_for_htmx(self):
        response = self.client.post(
            reverse("accounts:signup"), {**SIGNUP_PAYLOAD, "password1": "short"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/partials/signup_form.html")
        self.assertContains(response, "invalid-feedback")

    def test_registration_can_be_closed_from_admin_settings(self):
        from apps.core.models import SiteSettings

        site = SiteSettings.load()
        site.registration_open = False
        site.save()

        response = self.client.get(reverse("accounts:signup"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertFalse(User.objects.exists())

    def test_authenticated_users_are_redirected_away_from_signup(self):
        user = self.create_user()
        self.client.force_login(user)
        response = self.client.get(reverse("accounts:signup"))
        self.assertRedirects(response, reverse("accounts:dashboard"))


class LoginTests(AuthTestCase):
    def test_login_with_email(self):
        user = self.create_user()
        response = self.client.post(
            reverse("accounts:login"), {"username": user.email, "password": PASSWORD}
        )
        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertTrue(
            UserActivity.objects.filter(
                user=user, event=UserActivity.Event.LOGIN
            ).exists()
        )

    def test_login_htmx_sets_redirect_header(self):
        user = self.create_user()
        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.email, "password": PASSWORD},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["HX-Redirect"], reverse("accounts:dashboard"))

    def test_wrong_password_returns_200_partial(self):
        user = self.create_user()
        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.email, "password": "wrong-password"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "couldn&#x27;t sign you in", html=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        user = self.create_user()
        self.client.force_login(user)

        get_response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(post_response, reverse("core:home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(LOGIN_MAX_ATTEMPTS=2, LOGIN_LOCKOUT_SECONDS=900)
    def test_login_is_throttled_after_repeated_failures(self):
        user = self.create_user()
        for _ in range(2):
            self.client.post(
                reverse("accounts:login"),
                {"username": user.email, "password": "nope-nope"},
            )

        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.email, "password": PASSWORD},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertIn("Retry-After", response)
        self.assertFalse(User.objects.get(pk=user.pk).is_staff)


class ProfileTests(AuthTestCase):
    def test_profile_requires_login(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_profile_update(self):
        user = self.create_user(first_name="Ana")
        self.client.force_login(user)

        response = self.client.post(
            reverse("accounts:profile"),
            {
                "first_name": "Ana",
                "last_name": "Kovač",
                "phone": "+383 44 123 456",
                "headline": "Frontend developer · 5 years",
                "country": "XK",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))

        user.refresh_from_db()
        self.assertEqual(user.last_name, "Kovač")
        self.assertEqual(user.country, "XK")
        self.assertEqual(user.profile_completion, 83)

    def test_profile_completion_is_100_when_everything_filled(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        user = self.create_user(
            first_name="Ana",
            last_name="Kovač",
            phone="+383 44 123 456",
            headline="Developer",
            country="XK",
        )
        user.avatar = SimpleUploadedFile(
            "me.png",
            (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
                b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
            ),
            content_type="image/png",
        )
        user.save()
        self.assertEqual(user.profile_completion, 100)


class PasswordTests(AuthTestCase):
    def test_password_change(self):
        user = self.create_user()
        self.client.force_login(user)

        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW_PASSWORD))

    def test_password_reset_email_is_branded(self):
        from apps.core.models import SiteSettings

        site = SiteSettings.load()
        site.site_name = "Career Studio"
        site.contact_email = "hello@career.studio"
        site.save()

        user = self.create_user()
        response = self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("Career Studio", message.subject)
        self.assertIn(user.email, message.body)
        self.assertEqual(message.from_email, "Career Studio <hello@career.studio>")

    def test_password_reset_full_flow(self):
        user = self.create_user()
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)

        url = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose a new password")

        final_path = response.request["PATH_INFO"]
        response = self.client.post(
            final_path,
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW_PASSWORD))

    def test_invalid_reset_link_shows_friendly_message(self):
        user = self.create_user()
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        url = reverse(
            "accounts:password_reset_confirm",
            kwargs={"uidb64": uid, "token": "invalid-token"},
        )
        response = self.client.get(url, follow=True)
        self.assertContains(response, "This link is no longer valid", status_code=200)


class MasterProfileTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.client.force_login(self.user)

    def test_master_profile_page_saves_reusable_details(self):
        response = self.client.post(
            reverse("accounts:master_profile"),
            {
                "action": "save_profile",
                "about_me": "Experienced software engineer.",
                "career_interests": "Backend engineering",
                "nationality": "DE",
                "birthplace": "Berlin",
                "address": "Berlin, Germany",
                "work_authorization": "EU citizen",
                "website": "https://example.com",
                "linkedin_url": "",
                "github_url": "https://github.com/example",
                "driving_licences": "Category B",
                "hobbies": "Cycling",
            },
        )

        self.assertRedirects(response, reverse("accounts:master_profile"))
        profile = MasterProfile.objects.get(user=self.user)
        self.assertEqual(profile.about_me, "Experienced software engineer.")
        self.assertEqual(profile.nationality, "DE")

    def test_master_profile_adds_reusable_work_and_education(self):
        profile = MasterProfile.objects.create(user=self.user)
        response = self.client.post(
            reverse("accounts:master_profile"),
            {
                "action": "add",
                "section": "work",
                "designation": "Backend Developer",
                "company": "Example GmbH",
                "location": "Berlin",
                "start_date": "2022-01-01",
                "end_date": "",
                "is_current": "on",
                "responsibilities": "Built APIs.",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            ProfileWorkExperience.objects.filter(
                profile=profile,
                designation="Backend Developer",
            ).exists()
        )

        response = self.client.post(
            reverse("accounts:master_profile"),
            {
                "action": "add",
                "section": "education",
                "degree": "BSc Computer Science",
                "institution": "TU Berlin",
                "location": "Berlin",
                "start_date": "2018-10-01",
                "end_date": "2021-07-01",
                "grade": "2.1",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            ProfileEducation.objects.filter(
                profile=profile,
                degree="BSc Computer Science",
            ).exists()
        )

    def test_new_cv_prefills_from_master_profile(self):
        from apps.cvs.models import CV

        profile = MasterProfile.objects.create(
            user=self.user,
            about_me="Reusable summary.",
            address="Berlin",
        )
        ProfileWorkExperience.objects.create(
            profile=profile,
            designation="Engineer",
            company="Example",
            start_date=date(2020, 1, 1),
            is_current=True,
        )

        response = self.client.post(
            reverse("cvs:builder_new"),
            {
                "title": "Engineer CV",
                "target_role": "Backend Engineer",
                "template": "europass",
                "language": "en",
            },
        )

        cv = CV.objects.get(owner=self.user)
        self.assertEqual(cv.summary, "Reusable summary.")
        self.assertEqual(cv.address, "Berlin")
        self.assertTrue(cv.experiences.filter(designation="Engineer").exists())
