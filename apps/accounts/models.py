from __future__ import annotations

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.urls import reverse

from .constants import COUNTRY_CHOICES


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Email-based account with the Europass profile fields we need."""

    username = None
    email = models.EmailField("email address", unique=True)

    phone = models.CharField(max_length=40, blank=True)
    headline = models.CharField(
        max_length=120,
        blank=True,
        help_text="Short professional headline, e.g. “Frontend developer · 5 years”.",
    )
    country = models.CharField(
        max_length=2,
        choices=COUNTRY_CHOICES,
        blank=True,
        help_text="Used to pre-fill Europass personal information.",
    )
    avatar = models.ImageField(upload_to="avatars/%Y/%m/", blank=True, null=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    ai_mode = models.BooleanField(
        default=False,
        help_text="Whether the user has chosen AI-assisted CV tools.",
    )
    ai_data_sharing_consent_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ("-date_joined",)

    def __str__(self) -> str:
        return self.display_name

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("accounts:profile")

    # ------------------------------------------------------------------
    # Presentation helpers
    # ------------------------------------------------------------------
    @property
    def display_name(self) -> str:
        full_name = self.get_full_name().strip()
        return full_name or self.email

    @property
    def initials(self) -> str:
        first = (self.first_name or "").strip()[:1]
        last = (self.last_name or "").strip()[:1]
        if first or last:
            return f"{first}{last}".upper()
        return (self.email or "?")[:2].upper()

    @property
    def country_display(self) -> str:
        return dict(COUNTRY_CHOICES).get(self.country, "")

    # ------------------------------------------------------------------
    # Profile completeness
    # ------------------------------------------------------------------
    PROFILE_FIELDS = ("first_name", "last_name", "phone", "headline", "country", "avatar")

    @property
    def profile_completion(self) -> int:
        filled = sum(1 for field in self.PROFILE_FIELDS if getattr(self, field))
        return round(filled / len(self.PROFILE_FIELDS) * 100)

    @property
    def missing_profile_fields(self) -> list[str]:
        labels = {
            "first_name": "First name",
            "last_name": "Last name",
            "phone": "Phone number",
            "headline": "Professional headline",
            "country": "Country",
            "avatar": "Profile photo",
        }
        return [labels[f] for f in self.PROFILE_FIELDS if not getattr(self, f)]
