"""Editable, cached site configuration controlled from Django admin."""

from __future__ import annotations

import logging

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
