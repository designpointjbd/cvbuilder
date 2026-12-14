from __future__ import annotations

from django.conf import settings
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


class MasterProfile(models.Model):
    """Reusable account data that can be imported into one or many CV documents."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="master_profile",
    )
    about_me = models.TextField(max_length=1500, blank=True)
    career_interests = models.TextField(max_length=1000, blank=True)
    nationality = models.CharField(
        max_length=2,
        choices=COUNTRY_CHOICES,
        blank=True,
    )
    birthplace = models.CharField(max_length=150, blank=True)
    address = models.TextField(max_length=400, blank=True)
    work_authorization = models.CharField(max_length=300, blank=True)
    website = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    driving_licences = models.CharField(max_length=300, blank=True)
    hobbies = models.TextField(max_length=800, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "master Europass profile"
        verbose_name_plural = "master Europass profiles"

    def __str__(self) -> str:
        return f"{self.user.display_name} — master profile"


class ProfileWorkExperience(models.Model):
    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="work_experiences",
    )
    company = models.CharField(max_length=150)
    designation = models.CharField(max_length=150)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    responsibilities = models.TextField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "-pk")


class ProfileEducation(models.Model):
    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="education",
    )
    degree = models.CharField(max_length=150)
    institution = models.CharField(max_length=150)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    grade = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "-pk")


class ProfileSkill(models.Model):
    class Category(models.TextChoices):
        TECHNICAL = "technical", "Technical"
        SOFT = "soft", "Soft"
        DIGITAL = "digital", "Digital"

    class Level(models.TextChoices):
        BASIC = "basic", "Basic"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"
        EXPERT = "expert", "Expert"

    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="skills",
    )
    name = models.CharField(max_length=100)
    category = models.CharField(
        max_length=12,
        choices=Category.choices,
        default=Category.TECHNICAL,
    )
    level = models.CharField(
        max_length=12,
        choices=Level.choices,
        default=Level.INTERMEDIATE,
    )

    class Meta:
        ordering = ("category", "name")


class ProfileLanguage(models.Model):
    class Level(models.TextChoices):
        A1 = "a1", "A1 — Beginner"
        A2 = "a2", "A2 — Elementary"
        B1 = "b1", "B1 — Intermediate"
        B2 = "b2", "B2 — Upper intermediate"
        C1 = "c1", "C1 — Advanced"
        C2 = "c2", "C2 — Proficient"
        NATIVE = "native", "Native / bilingual"

    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="languages",
    )
    name = models.CharField(max_length=80)
    level = models.CharField(
        max_length=10,
        choices=Level.choices,
        default=Level.B2,
    )
    certificate = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ("name",)


class ProfileProject(models.Model):
    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=1000)
    url = models.URLField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date", "-pk")


class ProfileCertification(models.Model):
    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="certifications",
    )
    name = models.CharField(max_length=150)
    issuer = models.CharField(max_length=150)
    issue_date = models.DateField(null=True, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ("-issue_date", "-pk")


class ProfileAdditionalEntry(models.Model):
    class Category(models.TextChoices):
        PUBLICATION = "publication", "Publication"
        CONFERENCE = "conference", "Conference"
        COURSE = "course", "Course"
        VOLUNTEERING = "volunteering", "Volunteering"
        MEMBERSHIP = "membership", "Professional membership"
        HONOUR = "honour", "Honour / award"
        INTEREST = "interest", "Hobby / interest"

    profile = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name="additional_entries",
    )
    category = models.CharField(
        max_length=12,
        choices=Category.choices,
        default=Category.COURSE,
    )
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=800, blank=True)
    date = models.DateField(null=True, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ("category", "-date", "title")
