from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.core.models import SitePage, SiteSettings
from apps.core.storage import CloudinaryStorage

User = get_user_model()


class SiteSettingsModelTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_load_creates_singleton(self):
        site = SiteSettings.load()
        self.assertEqual(site.pk, SiteSettings.SINGLETON_PK)
        self.assertEqual(SiteSettings.objects.count(), 1)

    def test_load_is_cached(self):
        SiteSettings.load()
        with self.assertNumQueries(0):
            SiteSettings.load()

    def test_saving_invalidates_cache(self):
        site = SiteSettings.load()
        site.site_name = "Career Studio"
        site.save()
        self.assertEqual(SiteSettings.load().site_name, "Career Studio")

    def test_second_row_is_coerced_to_singleton(self):
        SiteSettings.load()
        SiteSettings(site_name="Duplicate").save()
        self.assertEqual(SiteSettings.objects.count(), 1)
        self.assertEqual(SiteSettings.objects.get().site_name, "Duplicate")

    def test_social_links_helper(self):
        site = SiteSettings.load()
        self.assertFalse(site.has_social_links)
        site.social_linkedin = "https://linkedin.com/company/example"
        site.save()
        self.assertTrue(site.has_social_links)
        self.assertEqual(site.social_links[0]["label"], "LinkedIn")


class SiteSettingsRenderingTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_home_page_uses_editable_branding(self):
        site = SiteSettings.load()
        site.site_name = "Career Studio"
        site.tagline = "CVs that get replies."
        site.contact_email = "hello@career.studio"
        site.save()

        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Career Studio")
        self.assertContains(response, "CVs that get replies.")
        self.assertContains(response, "hello@career.studio")

    def test_homepage_copy_and_features_are_editable(self):
        page = SitePage.objects.get(slug=SitePage.Slug.HOME)
        page.heading = "A headline from the CMS"
        page.feature_heading = "CMS-managed features"
        page.save()
        feature = page.blocks.get(heading="Europass structure")
        feature.heading = "A custom feature"
        feature.body = "<script>alert(1)</script>"
        feature.save()

        response = self.client.get(reverse("core:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A headline from the CMS")
        self.assertContains(response, "CMS-managed features")
        self.assertContains(response, "A custom feature")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;", html=False)
        self.assertNotContains(response, "<script>alert(1)</script>", html=False)

    def test_homepage_promotes_the_reusable_profile_and_cover_letter_workflow(self):
        response = self.client.get(reverse("core:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your complete job-application toolkit")
        self.assertContains(response, "Reusable career profile")
        self.assertContains(response, "CVs tailored to each role")
        self.assertContains(response, "A separate cover-letter library")
        self.assertContains(response, "multiple versions")
        self.assertContains(response, "Vacancy-aware writing")
        self.assertContains(response, "Write your cover letter")

    def test_about_page_uses_editable_content_blocks(self):
        page = SitePage.objects.get(slug=SitePage.Slug.ABOUT)
        block = page.blocks.first()
        block.body = "Updated text from the admin."
        block.save()

        response = self.client.get(reverse("core:about"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Updated text from the admin.")

    def test_unpublished_page_is_not_public(self):
        page = SitePage.objects.get(slug=SitePage.Slug.PRIVACY)
        page.is_published = False
        page.save()

        self.assertEqual(self.client.get(reverse("core:privacy")).status_code, 404)

    def test_staff_can_manage_cms_templates_and_activity_in_admin(self):
        staff = User.objects.create_superuser(
            email="admin@example.com", password="S3curePass!2026"
        )
        self.client.force_login(staff)

        routes = (
            reverse("admin:core_sitepage_changelist"),
            reverse("admin:core_sitepage_change", args=[SitePage.objects.get(slug="home").pk]),
            reverse("admin:cvs_cvtemplate_changelist"),
            reverse("admin:core_useractivity_changelist"),
            reverse("admin:accounts_user_change", args=[staff.pk]),
        )
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)

    def test_health_endpoint(self):
        response = self.client.get(reverse("core:health"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["database"], "ok")


class MaintenanceModeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.site = SiteSettings.load()
        self.site.maintenance_mode = True
        self.site.save()

    def tearDown(self):
        cache.clear()

    def test_visitors_see_maintenance_page(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 503)
        self.assertTemplateUsed(response, "core/maintenance.html")
        self.assertEqual(response["Retry-After"], "300")

    def test_health_check_stays_available(self):
        response = self.client.get(reverse("core:health"))
        self.assertEqual(response.status_code, 200)

    def test_login_page_stays_available(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)

    def test_staff_bypass_maintenance(self):
        staff = User.objects.create_user(
            email="staff@example.com", password="S3curePass!2026", is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)


class CloudinaryStorageUnitTests(SimpleTestCase):
    def test_split_name(self):
        self.assertEqual(
            CloudinaryStorage.split_name("avatars/2026/12/abc123.jpg"),
            ("avatars/2026/12/abc123", "jpg"),
        )

    def test_resource_type_detection(self):
        self.assertEqual(CloudinaryStorage.resource_type_for("jpg"), "image")
        self.assertEqual(CloudinaryStorage.resource_type_for("png"), "image")
        self.assertEqual(CloudinaryStorage.resource_type_for("pdf"), "raw")
        self.assertEqual(CloudinaryStorage.resource_type_for("mp4"), "video")

    @override_settings(
        CLOUDINARY_CLOUD_NAME="demo",
        CLOUDINARY_API_KEY="key",
        CLOUDINARY_API_SECRET="secret",
    )
    def test_url_builds_cloudinary_url(self):
        storage = CloudinaryStorage(folder="cvbuilder")
        url = storage.url("avatars/2026/12/abc123.jpg")
        self.assertIn("res.cloudinary.com/demo", url)
        self.assertIn("abc123", url)

    def test_available_name_is_randomised(self):
        storage = CloudinaryStorage()
        name = storage.get_available_name("avatars/photo.png")
        self.assertTrue(name.startswith("avatars/"))
        self.assertTrue(name.endswith(".png"))
        self.assertNotIn("photo", name)
