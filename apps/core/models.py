"""Editable, cached site configuration controlled from Django admin."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.utils import OperationalError, ProgrammingError

logger = logging.getLogger(__name__)

HEX_COLOR_VALIDATOR = RegexValidator(
    regex=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$",
    message="Enter a hex colour such as #003399.",
)


class SiteSettings(models.Model):
    """Singleton row (always pk=1) holding branding and contact information.

    Values are cached in Redis for fast access on every request. Any save or
    delete invalidates the cache, so changes made in admin show up immediately.
    """

    SINGLETON_PK = 1
    CACHE_KEY = "core:site_settings"

    # Branding -----------------------------------------------------------------
    site_name = models.CharField(
        max_length=80, default="Europass CV Builder", help_text="Shown in the navbar, emails and page titles."
    )
    tagline = models.CharField(
        max_length=160,
        default="Build a professional European CV in minutes.",
        help_text="Short marketing line used on the home page and auth screens.",
    )
    meta_description = models.CharField(
        max_length=300,
        blank=True,
        default="Create free, standards-compliant Europass CVs and export them as polished PDFs.",
        help_text="Default SEO description for pages that do not define their own.",
    )
    logo = models.ImageField(
        upload_to="site/logo/",
        blank=True,
        null=True,
        help_text="Optional. A transparent PNG/SVG works best; height is capped at 40px.",
    )
    favicon = models.ImageField(
        upload_to="site/favicon/",
        blank=True,
        null=True,
        help_text="Optional. Square image, at least 64x64.",
    )

    # Theme --------------------------------------------------------------------
    primary_color = models.CharField(
        max_length=7,
        default="#003399",
        validators=[HEX_COLOR_VALIDATOR],
        help_text="Primary brand colour (EU blue by default).",
    )
    accent_color = models.CharField(
        max_length=7,
        default="#FFCC00",
        validators=[HEX_COLOR_VALIDATOR],
        help_text="Accent colour used for highlights and call-to-action details.",
    )

    # Contact ------------------------------------------------------------------
    contact_email = models.EmailField(blank=True, default="hello@example.com")
    contact_phone = models.CharField(max_length=40, blank=True)
    contact_address = models.CharField(max_length=200, blank=True)
    footer_text = models.CharField(
        max_length=200,
        blank=True,
        default="Made with care for job seekers across Europe.",
    )

    # Social -------------------------------------------------------------------
    social_linkedin = models.URLField(blank=True)
    social_x = models.URLField(blank=True, verbose_name="X / Twitter")
    social_facebook = models.URLField(blank=True)
    social_instagram = models.URLField(blank=True)
    social_github = models.URLField(blank=True)

    # Feature toggles ----------------------------------------------------------
    registration_open = models.BooleanField(
        default=True, help_text="Turn off to hide the sign-up form and block new accounts."
    )
    maintenance_mode = models.BooleanField(
        default=False,
        help_text="Show a maintenance page to visitors. Staff can still log in and browse the site.",
    )
    maintenance_message = models.TextField(
        blank=True,
        default="We are carrying out scheduled maintenance and will be back shortly. Thanks for your patience!",
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Site settings"
        verbose_name_plural = "Site settings"

    def __str__(self) -> str:
        return self.site_name

    def save(self, *args, **kwargs):
        # Enforce the singleton: every save writes to pk=1.
        self.pk = self.SINGLETON_PK
        with transaction.atomic():
            super().save(*args, **kwargs)
        cache.delete(self.CACHE_KEY)

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        cache.delete(self.CACHE_KEY)
        return result

    def clean(self) -> None:
        if self.site_name.strip() == "":
            raise ValidationError({"site_name": "Please provide a site name."})
        if self.logo and self.logo.size > 3 * 1024 * 1024:
            raise ValidationError({"logo": "Logo files must be 3 MB or smaller."})
        if self.favicon and self.favicon.size > 1024 * 1024:
            raise ValidationError({"favicon": "Favicon files must be 1 MB or smaller."})

    # ------------------------------------------------------------------
    # Cached accessors
    # ------------------------------------------------------------------
    @classmethod
    def load(cls) -> "SiteSettings":
        """Return the singleton, cached; never raises before migrations run."""
        cached = cache.get(cls.CACHE_KEY)
        if cached is not None:
            return cached

        try:
            obj = cls.objects.filter(pk=cls.SINGLETON_PK).first()
            if obj is None:
                obj = cls(pk=cls.SINGLETON_PK)
                obj.save()
        except (OperationalError, ProgrammingError):
            # Database not migrated yet (first boot, running checks, etc.).
            logger.debug("Site settings unavailable; using in-memory defaults.")
            return cls(pk=cls.SINGLETON_PK)

        cache.set(cls.CACHE_KEY, obj, timeout=cls._cache_ttl())
        return obj

    @staticmethod
    def _cache_ttl() -> int:
        from django.conf import settings

        return int(getattr(settings, "SITE_SETTINGS_CACHE_TTL", 300))

    @property
    def has_social_links(self) -> bool:
        return any(
            (
                self.social_linkedin,
                self.social_x,
                self.social_facebook,
                self.social_instagram,
                self.social_github,
            )
        )

    @property
    def social_links(self) -> list[dict[str, str]]:
        candidates = [
            ("LinkedIn", self.social_linkedin),
            ("X", self.social_x),
            ("Facebook", self.social_facebook),
            ("Instagram", self.social_instagram),
            ("GitHub", self.social_github),
        ]
        return [{"label": label, "url": url} for label, url in candidates if url]


class SitePage(models.Model):
    class Slug(models.TextChoices):
        HOME = "home", "Home"
        ABOUT = "about", "About"
        TERMS = "terms", "Terms of Service"
        PRIVACY = "privacy", "Privacy Policy"

    slug = models.CharField(max_length=20, choices=Slug.choices, unique=True)
    title = models.CharField(max_length=100)
    eyebrow = models.CharField(max_length=80, blank=True)
    heading = models.CharField(max_length=180)
    intro = models.TextField(blank=True)
    feature_heading = models.CharField(max_length=160, blank=True)
    feature_intro = models.CharField(max_length=240, blank=True)
    steps_heading = models.CharField(max_length=160, blank=True)
    steps_intro = models.CharField(max_length=240, blank=True)
    cta_heading = models.CharField(max_length=160, blank=True)
    cta_intro = models.CharField(max_length=240, blank=True)
    seo_description = models.CharField(max_length=300, blank=True)
    is_published = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("slug",)
        verbose_name = "website page"
        verbose_name_plural = "website pages"

    def __str__(self) -> str:
        return self.get_slug_display()


class AISettings(models.Model):
    """Superuser-managed OpenAI-compatible API settings."""

    SINGLETON_PK = 1
    GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
    GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
    GEMINI_API_URL = (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    GEMINI_DEFAULT_MODEL = "gemini-2.5-flash"
    DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
    DEEPSEEK_DEFAULT_MODEL = "deepseek-chat"

    class Provider(models.TextChoices):
        OPENAI_COMPATIBLE = "openai-compatible", "OpenAI-compatible"
        GROQ = "groq", "Groq"
        GEMINI = "gemini", "Google Gemini"
        DEEPSEEK = "deepseek", "DeepSeek"

    enabled = models.BooleanField(
        default=False,
        help_text="Enable AI tools for users who choose AI mode.",
    )
    provider = models.CharField(
        max_length=20,
        choices=Provider.choices,
        default=Provider.OPENAI_COMPATIBLE,
        help_text="Choose Groq, Gemini or DeepSeek, or configure an OpenAI-compatible endpoint.",
    )
    api_url = models.URLField(
        max_length=500,
        default="https://api.openai.com/v1/chat/completions",
        help_text="OpenAI-compatible chat-completions endpoint. External endpoints must use HTTPS.",
    )
    model = models.CharField(max_length=120, blank=True)
    api_key = models.CharField(max_length=500, blank=True)
    groq_api_key = models.CharField(
        max_length=500,
        blank=True,
        help_text="Groq API key used only when the Groq provider is selected.",
    )
    groq_model = models.CharField(
        max_length=120,
        default=GROQ_DEFAULT_MODEL,
        help_text="Groq model used for summaries, suggestions, cover letters and ATS checks.",
    )
    gemini_api_key = models.CharField(
        max_length=500,
        blank=True,
        help_text="Google Gemini API key used only when Gemini is selected.",
    )
    gemini_model = models.CharField(
        max_length=120,
        default=GEMINI_DEFAULT_MODEL,
        help_text="Gemini model used for summaries, suggestions, cover letters and ATS checks.",
    )
    deepseek_api_key = models.CharField(
        max_length=500,
        blank=True,
        help_text="DeepSeek API key used only when DeepSeek is selected.",
    )
    deepseek_model = models.CharField(
        max_length=120,
        default=DEEPSEEK_DEFAULT_MODEL,
        help_text="DeepSeek model used for summaries, suggestions, cover letters and ATS checks.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "AI configuration"
        verbose_name_plural = "AI configuration"

    def __str__(self) -> str:
        return "AI configuration"

    @classmethod
    def load(cls) -> AISettings:
        obj, _ = cls.objects.get_or_create(pk=cls.SINGLETON_PK)
        return obj

    @property
    def is_configured(self) -> bool:
        if not self.enabled:
            return False
        if self.provider == self.Provider.GROQ:
            return bool(
                self.GROQ_API_URL
                and self.groq_model.strip()
                and self.groq_api_key
            )
        if self.provider == self.Provider.GEMINI:
            return bool(
                self.GEMINI_API_URL
                and self.gemini_model.strip()
                and self.gemini_api_key
            )
        if self.provider == self.Provider.DEEPSEEK:
            return bool(
                self.DEEPSEEK_API_URL
                and self.deepseek_model.strip()
                and self.deepseek_api_key
            )
        return bool(self.api_url and self.model.strip() and self.api_key)

    @property
    def effective_api_url(self) -> str:
        if self.provider == self.Provider.GROQ:
            return self.GROQ_API_URL
        if self.provider == self.Provider.GEMINI:
            return self.GEMINI_API_URL
        if self.provider == self.Provider.DEEPSEEK:
            return self.DEEPSEEK_API_URL
        return self.api_url

    @property
    def effective_model(self) -> str:
        if self.provider == self.Provider.GROQ:
            return self.groq_model.strip() or self.GROQ_DEFAULT_MODEL
        if self.provider == self.Provider.GEMINI:
            return self.gemini_model.strip() or self.GEMINI_DEFAULT_MODEL
        if self.provider == self.Provider.DEEPSEEK:
            return self.deepseek_model.strip() or self.DEEPSEEK_DEFAULT_MODEL
        return self.model.strip()

    @property
    def effective_api_key(self) -> str:
        if self.provider == self.Provider.GROQ:
            return self.groq_api_key
        if self.provider == self.Provider.GEMINI:
            return self.gemini_api_key
        if self.provider == self.Provider.DEEPSEEK:
            return self.deepseek_api_key
        return self.api_key

    def clean(self) -> None:
        parsed = urlsplit(self.api_url)
        if parsed.scheme != "https" and parsed.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValidationError(
                {"api_url": "Use HTTPS for external AI providers."}
            )

    def save(self, *args, **kwargs):
        self.pk = self.SINGLETON_PK
        super().save(*args, **kwargs)


class SitePageBlock(models.Model):
    class Type(models.TextChoices):
        CONTENT = "content", "Content section"
        FEATURE = "feature", "Homepage feature"
        STEP = "step", "Homepage step"
        CALLOUT = "callout", "Homepage callout"

    page = models.ForeignKey(SitePage, on_delete=models.CASCADE, related_name="blocks")
    block_type = models.CharField(max_length=12, choices=Type.choices, default=Type.CONTENT)
    icon = models.CharField(max_length=16, blank=True)
    heading = models.CharField(max_length=160)
    body = models.TextField(
        blank=True,
        help_text="Plain text only. Line breaks are preserved and HTML is escaped.",
    )
    image = models.ImageField(
        upload_to="site/blocks/%Y/%m/",
        blank=True,
        null=True,
        help_text="Optional image shown with this content block.",
    )
    image_alt = models.CharField(
        max_length=160,
        blank=True,
        help_text="Describe the image for accessibility. Leave blank for decorative images.",
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "pk")
        verbose_name = "page content block"
        verbose_name_plural = "page content blocks"

    def __str__(self) -> str:
        return self.heading


class UserActivity(models.Model):
    class Event(models.TextChoices):
        SIGNUP = "signup", "Account created"
        LOGIN = "login", "Signed in"
        CV_CREATED = "cv_created", "CV created"
        CV_UPDATED = "cv_updated", "CV updated"
        CV_DELETED = "cv_deleted", "CV deleted"
        CV_DUPLICATED = "cv_duplicated", "CV duplicated"
        CV_EXPORTED = "cv_exported", "CV exported"
        SECTION_ADDED = "section_added", "CV section added"
        SECTION_UPDATED = "section_updated", "CV section updated"
        SECTION_DELETED = "section_deleted", "CV section deleted"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="activity_events",
    )
    cv = models.ForeignKey(
        "cvs.CV",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="activity_events",
    )
    event = models.CharField(max_length=20, choices=Event.choices)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "user activity"
        verbose_name_plural = "user activity"

    def __str__(self) -> str:
        return f"{self.get_event_display()} · {self.user}"
