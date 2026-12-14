"""CV documents and their Europass content sections.

Module 2 covers the document shell (title, target role, summary, template and
language). Module 3 adds personal details plus the repeatable Europass sections:
work experience, education, skills, languages, projects, certifications,
references and additional information.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


def _month_label(value) -> str:
    return value.strftime("%b %Y") if value else ""



class CV(models.Model):
    class Template(models.TextChoices):
        EUROPASS = "europass", "Europass classic"
        MODERN = "modern", "Modern sidebar"
        MINIMAL = "minimal", "Minimal / ATS"
        CORPORATE = "corporate", "Corporate"
        TWO_COLUMN = "two_column", "Two column"
        EXECUTIVE = "executive", "Executive"
        CREATIVE = "creative", "Creative"
        PORTFOLIO = "portfolio", "Portfolio"

    class Language(models.TextChoices):
        EN = "en", "English"
        DE = "de", "German"
        FR = "fr", "French"
        IT = "it", "Italian"
        ES = "es", "Spanish"
        SQ = "sq", "Albanian"
        MK = "mk", "Macedonian"
        SR = "sr", "Serbian"
        HR = "hr", "Croatian"
        PL = "pl", "Polish"
        PT = "pt", "Portuguese"
        NL = "nl", "Dutch"
        TR = "tr", "Turkish"
        EL = "el", "Greek"

    class FontFamily(models.TextChoices):
        INTER = "inter", "Inter"
        ARIAL = "arial", "Arial"
        GEORGIA = "georgia", "Georgia"
        TIMES = "times", "Times New Roman"
        VERDANA = "verdana", "Verdana"

    class SectionChronology(models.TextChoices):
        REVERSE = "reverse", "Most recent first"
        CUSTOM = "custom", "My custom order"

    color_validator = RegexValidator(
        regex=r"^#[0-9a-fA-F]{6}$",
        message="Enter a six-digit hex colour such as #003399.",
    )

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cvs",
    )
    title = models.CharField(
        max_length=120,
        help_text="Internal name so you can tell your CVs apart.",
    )
    target_role = models.CharField(
        max_length=120,
        blank=True,
        help_text="The job title you are applying for, e.g. “Frontend Developer”.",
    )
    summary = models.TextField(
        max_length=1500,
        blank=True,
        help_text="A short Europass profile: who you are, what you do best and what you want next.",
    )
    template = models.CharField(
        max_length=20,
        choices=Template.choices,
        default=Template.EUROPASS,
    )
    language = models.CharField(
        max_length=5,
        choices=Language.choices,
        default=Language.EN,
        help_text="Language for printed CV headings and labels; entered content is not translated.",
    )
    primary_color = models.CharField(
        max_length=7,
        default="#003399",
        validators=(color_validator,),
        help_text="Color used for CV headings and key accents.",
    )
    accent_color = models.CharField(
        max_length=7,
        default="#FFCC00",
        validators=(color_validator,),
        help_text="Secondary color used for decorative accents.",
    )
    font_family = models.CharField(
        max_length=8,
        choices=FontFamily.choices,
        default=FontFamily.INTER,
        help_text="Font used in the CV preview and exported document.",
    )
    chronology = models.CharField(
        max_length=8,
        choices=SectionChronology.choices,
        default=SectionChronology.REVERSE,
        help_text="How dated sections are ordered in the CV.",
    )
    section_order = models.JSONField(default=list, blank=True)
    hidden_sections = models.JSONField(default=list, blank=True)
    excluded_entries = models.JSONField(default=dict, blank=True)

    # -- Personal details (pre-filled from the account, editable per CV) ------
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(
        max_length=400,
        blank=True,
        help_text="Street, city, postal code and country, as they should appear on the CV.",
    )
    photo = models.ImageField(upload_to="cv_photos/%Y/%m/", blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        verbose_name = "CV"
        verbose_name_plural = "CVs"
        indexes = [
            models.Index(fields=("owner", "-updated_at"), name="cv_owner_updated_idx"),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def template_name(self) -> str:
        if not hasattr(self, "_template_name_cache"):
            self._template_name_cache = (
                CVTemplate.objects.filter(pk=self.template)
                .values_list("name", flat=True)
                .first()
                or self.get_template_display()
            )
        return self._template_name_cache

    def get_absolute_url(self) -> str:
        return reverse("cvs:editor", args=[self.pk])

    # ------------------------------------------------------------------
    # Personal details (CV values win; account values are the fallback)
    # ------------------------------------------------------------------
    @property
    def display_name(self) -> str:
        full_name = f"{(self.first_name or '').strip()} {(self.last_name or '').strip()}".strip()
        return full_name or self.owner.display_name

    @property
    def contact_email(self) -> str:
        return (self.email or "").strip() or self.owner.email

    @property
    def contact_phone(self) -> str:
        return (self.phone or "").strip() or (self.owner.phone or "")

    @property
    def address_lines(self) -> list[str]:
        return [line.strip() for line in (self.address or "").splitlines() if line.strip()]

    @property
    def has_photo(self) -> bool:
        return bool(self.photo or self.owner.avatar)

    def prefill_from_owner(self) -> None:
        """Copy account details onto a new CV without overwriting edits."""
        owner = self.owner
        self.first_name = self.first_name or owner.first_name
        self.last_name = self.last_name or owner.last_name
        self.email = self.email or owner.email
        self.phone = self.phone or owner.phone

    # ------------------------------------------------------------------
    # Completion
    # ------------------------------------------------------------------
    # (key, weight, label) — weights sum to 100.
    COMPLETION_WEIGHTS: tuple[tuple[str, int, str], ...] = (
        ("target_role", 15, "Target role"),
        ("summary", 20, "Professional summary"),
        ("name", 10, "Your name"),
        ("email", 5, "Email address"),
        ("phone", 10, "Phone number"),
        ("address", 10, "Address"),
        ("photo", 5, "Photo"),
        ("experience", 10, "Work experience"),
        ("education", 10, "Education"),
        ("skills", 5, "Skills"),
    )

    def _has_section(self, manager_name: str) -> bool:
        """Whether a related section has entries, reusing prefetched results."""
        cache = getattr(self, "_prefetched_objects_cache", {})
        if manager_name in cache:
            return bool(cache[manager_name])
        return getattr(self, manager_name).exists()

    def completion_checks(self) -> tuple[int, list[str]]:
        values = {
            "target_role": bool(self.target_role.strip()),
            "summary": bool(self.summary.strip()),
            "name": bool(self.first_name.strip() and self.last_name.strip())
            or bool(self.owner.get_full_name().strip()),
            "email": bool(self.contact_email),
            "phone": bool(self.contact_phone),
            "address": bool(self.address.strip()),
            "photo": self.has_photo,
            "experience": self._has_section("experiences"),
            "education": self._has_section("education"),
            "skills": self._has_section("skills"),
        }
        score = sum(weight for key, weight, _ in self.COMPLETION_WEIGHTS if values[key])
        missing = [label for key, _, label in self.COMPLETION_WEIGHTS if not values[key]]
        return score, missing

    @property
    def completion(self) -> int:
        return self.completion_checks()[0]

    @property
    def missing_items(self) -> list[str]:
        return self.completion_checks()[1]

    @property
    def is_ready(self) -> bool:
        return self.completion >= 80

    @property
    def estimated_pages(self) -> int:
        text_weight = len((self.summary or "").strip()) + len((self.address or "").strip())
        for manager_name in (
            "experiences",
            "education",
            "skills",
            "cv_languages",
            "projects",
            "certifications",
            "references",
            "additional",
        ):
            for item in getattr(self, manager_name).all():
                text_weight += sum(
                    len(str(getattr(item, field.name, "") or ""))
                    for field in item._meta.concrete_fields
                    if field.name not in {"id", "cv", "created_at", "updated_at", "sort_order"}
                )
        if text_weight == 0:
            return 1
        return max(1, (text_weight + 3000) // 3200)

    @property
    def page_warning(self) -> str:
        pages = self.estimated_pages
        if pages == 1:
            return "The current content is estimated to fit on one A4 page."
        if pages == 2:
            return "The current content is estimated to need two A4 pages. Review spacing and remove less relevant detail if you prefer a shorter CV."
        return f"The current content is estimated to need {pages} A4 pages. Use only the strongest evidence and limit repeated detail."

    @property
    def status_label(self) -> str:
        if self.is_ready:
            return "Ready to send"
        if self.completion >= 40:
            return "In progress"
        return "Just started"


class CVTemplate(models.Model):
    """Admin-managed availability and labels for the built-in CV layouts."""

    slug = models.CharField(max_length=20, primary_key=True)
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=180, blank=True)
    preview_image = models.ImageField(
        upload_to="cv_templates/previews/%Y/%m/",
        blank=True,
        null=True,
        help_text="Optional preview image shown in the CV template gallery.",
    )
    is_premium = models.BooleanField(
        default=False,
        help_text="Premium layouts are available only with an active paid subscription.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Inactive layouts remain on existing CVs but cannot be selected for new or changed CVs.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        verbose_name = "CV template"
        verbose_name_plural = "CV templates"

    def __str__(self) -> str:
        return self.name


# ---------------------------------------------------------------------------
# Europass content sections
# ---------------------------------------------------------------------------


class CVSection(models.Model):
    """Shared behaviour for repeatable CV entries."""

    cv = models.ForeignKey(CV, on_delete=models.CASCADE)
    sort_order = models.PositiveIntegerField(default=0)
    is_included = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    @property
    def date_range(self) -> str:
        start = _month_label(getattr(self, "start_date", None))
        end = (
            "Present"
            if getattr(self, "is_current", False)
            else _month_label(getattr(self, "end_date", None))
        )
        if start and end:
            return f"{start} – {end}"
        return start or end or ""


class WorkExperience(CVSection):
    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="experiences", verbose_name="CV"
    )
    company = models.CharField(max_length=150)
    designation = models.CharField(max_length=150, verbose_name="Job title")
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField("I currently work here", default=False)
    responsibilities = models.TextField(
        max_length=2000,
        blank=True,
        help_text="Use a strong action verb and measurable evidence. Example: “Created a dashboard that cut reporting time by 30%.”",
    )

    class Meta(CVSection.Meta):
        ordering = ("-start_date", "-pk")
        verbose_name = "work experience"
        verbose_name_plural = "work experience"

    def __str__(self) -> str:
        return f"{self.designation} · {self.company}"

    def clean(self):
        super().clean()
        if self.is_current:
            self.end_date = None
        elif self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date cannot be before the start date."})

    @property
    def responsibility_lines(self) -> list[str]:
        return [line.strip("-• \t") for line in (self.responsibilities or "").splitlines() if line.strip()]


class Education(CVSection):
    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="education", verbose_name="CV"
    )
    degree = models.CharField(max_length=150, verbose_name="Degree / qualification")
    institution = models.CharField(max_length=150)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField("I am still studying here", default=False)
    grade = models.CharField(
        max_length=60, blank=True, help_text="Grade, GPA or classification (optional)."
    )

    class Meta(CVSection.Meta):
        ordering = ("-start_date", "-pk")
        verbose_name = "education"
        verbose_name_plural = "education"

    def __str__(self) -> str:
        return f"{self.degree} · {self.institution}"

    def clean(self):
        super().clean()
        if self.is_current:
            self.end_date = None
        elif self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date cannot be before the start date."})


class Skill(CVSection):
    class Category(models.TextChoices):
        TECHNICAL = "technical", "Technical"
        SOFT = "soft", "Soft"
        DIGITAL = "digital", "Digital"

    class Level(models.TextChoices):
        BASIC = "basic", "Basic"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"
        EXPERT = "expert", "Expert"

    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="skills", verbose_name="CV"
    )
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.TECHNICAL)
    level = models.CharField(max_length=12, choices=Level.choices, default=Level.INTERMEDIATE)

    class Meta(CVSection.Meta):
        ordering = ("category", "name")
        verbose_name = "skill"
        verbose_name_plural = "skills"

    def __str__(self) -> str:
        return self.name


class CVLanguage(CVSection):
    class Level(models.TextChoices):
        A1 = "a1", "A1 — Beginner"
        A2 = "a2", "A2 — Elementary"
        B1 = "b1", "B1 — Intermediate"
        B2 = "b2", "B2 — Upper intermediate"
        C1 = "c1", "C1 — Advanced"
        C2 = "c2", "C2 — Proficient"
        NATIVE = "native", "Native / bilingual"

    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="cv_languages", verbose_name="CV"
    )
    name = models.CharField(max_length=80)
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.B2)
    certificate = models.CharField(
        max_length=150, blank=True, help_text="Optional certificate or test (e.g. IELTS 7.5)."
    )

    class Meta(CVSection.Meta):
        ordering = ("name",)
        verbose_name = "language"
        verbose_name_plural = "languages"

    def __str__(self) -> str:
        return f"{self.name} ({self.get_level_display()})"


class Project(CVSection):
    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="projects", verbose_name="CV"
    )
    title = models.CharField(max_length=150)
    description = models.TextField(
        max_length=1000, help_text="What the project does, your role and the outcome."
    )
    url = models.URLField(blank=True, help_text="Optional link to the project or repository.")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    class Meta(CVSection.Meta):
        ordering = ("-start_date", "-pk")
        verbose_name = "project"
        verbose_name_plural = "projects"

    def __str__(self) -> str:
        return self.title

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date cannot be before the start date."})


class Certification(CVSection):
    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="certifications", verbose_name="CV"
    )
    name = models.CharField(max_length=150)
    issuer = models.CharField(max_length=150)
    issue_date = models.DateField(null=True, blank=True)
    url = models.URLField(blank=True, help_text="Optional link to the credential.")

    class Meta(CVSection.Meta):
        ordering = ("-issue_date", "-pk")
        verbose_name = "certification"
        verbose_name_plural = "certifications"

    def __str__(self) -> str:
        return self.name

    @property
    def issued_label(self) -> str:
        return _month_label(self.issue_date)


class Reference(CVSection):
    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="references", verbose_name="CV"
    )
    name = models.CharField(max_length=150)
    job_title = models.CharField(max_length=150, blank=True)
    company = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    relationship = models.CharField(
        max_length=100, blank=True, help_text="e.g. “Direct manager at Acme”."
    )

    class Meta(CVSection.Meta):
        ordering = ("name",)
        verbose_name = "reference"
        verbose_name_plural = "references"

    def __str__(self) -> str:
        return self.name


class AdditionalEntry(CVSection):
    class Category(models.TextChoices):
        PUBLICATION = "publication", "Publication"
        CONFERENCE = "conference", "Conference"
        COURSE = "course", "Course"
        VOLUNTEERING = "volunteering", "Volunteering"
        MEMBERSHIP = "membership", "Professional membership"
        HONOUR = "honour", "Honour / award"
        AWARD = "award", "Award"
        INTEREST = "interest", "Interest"
        ACHIEVEMENT = "achievement", "Achievement"

    cv = models.ForeignKey(
        CV, on_delete=models.CASCADE, related_name="additional", verbose_name="CV"
    )
    category = models.CharField(
        max_length=12, choices=Category.choices, default=Category.ACHIEVEMENT
    )
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=800, blank=True)

    class Meta(CVSection.Meta):
        ordering = ("category", "title")
        verbose_name = "additional entry"
        verbose_name_plural = "additional information"

    def __str__(self) -> str:
        return self.title


class CoverLetter(models.Model):
    class Template(models.TextChoices):
        CLASSIC = "classic", "Classic"
        MODERN = "modern", "Modern"
        MINIMAL = "minimal", "Minimal"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        READY = "ready", "Ready to send"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cover_letters",
    )
    cv = models.ForeignKey(
        CV,
        on_delete=models.SET_NULL,
        related_name="cover_letters",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=120, default="Untitled cover letter")
    application_name = models.CharField(
        max_length=160,
        blank=True,
        help_text="Use the same application name to keep related letter versions together.",
    )
    employer = models.CharField(max_length=160, blank=True)
    position = models.CharField(max_length=160, blank=True)
    vacancy_reference = models.CharField(max_length=160, blank=True)
    vacancy_url = models.URLField(blank=True)
    letter_date = models.DateField(default=timezone.localdate)
    subject = models.CharField(max_length=200, blank=True)
    language = models.CharField(
        max_length=5,
        choices=CV.Language.choices,
        default=CV.Language.EN,
    )
    template = models.CharField(
        max_length=12,
        choices=Template.choices,
        default=Template.CLASSIC,
    )
    motivation = models.TextField(max_length=2000, blank=True)
    skills_evidence = models.TextField(max_length=3000, blank=True)
    employer_fit = models.TextField(max_length=2000, blank=True)
    vacancy_text = models.TextField(max_length=8000, blank=True)
    keywords = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        indexes = [
            models.Index(
                fields=("owner", "-updated_at"),
                name="letter_owner_updated_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def word_count(self) -> int:
        text = " ".join(
            (self.motivation, self.skills_evidence, self.employer_fit)
        )
        return len(text.split())

    @property
    def is_over_one_page_target(self) -> bool:
        return self.word_count > 500

    @property
    def greeting(self) -> str:
        return {
            CV.Language.EN: "Dear Hiring Manager,",
            CV.Language.DE: "Sehr geehrte Damen und Herren,",
            CV.Language.FR: "Madame, Monsieur,",
            CV.Language.IT: "Gentile responsabile delle assunzioni,",
            CV.Language.ES: "Estimado/a responsable de selección:",
            CV.Language.SQ: "I nderuar përgjegjës i rekrutimit,",
            CV.Language.MK: "Почитуван/а,",
            CV.Language.SR: "Poštovani,",
            CV.Language.HR: "Poštovani,",
            CV.Language.PL: "Szanowni Państwo,",
            CV.Language.PT: "Exmo(a). Senhor(a),",
            CV.Language.NL: "Geachte heer/mevrouw,",
            CV.Language.TR: "Sayın Yetkili,",
            CV.Language.EL: "Αξιότιμε κύριε/κυρία,",
        }.get(self.language, "Dear Hiring Manager,")

    @property
    def closing(self) -> str:
        return {
            CV.Language.EN: "Yours sincerely,",
            CV.Language.DE: "Mit freundlichen Grüßen",
            CV.Language.FR: "Je vous prie d’agréer, Madame, Monsieur, mes salutations distinguées.",
            CV.Language.IT: "Cordiali saluti,",
            CV.Language.ES: "Atentamente,",
            CV.Language.SQ: "Me respekt,",
            CV.Language.MK: "Со почит,",
            CV.Language.SR: "S poštovanjem,",
            CV.Language.HR: "S poštovanjem,",
            CV.Language.PL: "Z poważaniem,",
            CV.Language.PT: "Com os melhores cumprimentos,",
            CV.Language.NL: "Met vriendelijke groet,",
            CV.Language.TR: "Saygılarımla,",
            CV.Language.EL: "Με εκτίμηση,",
        }.get(self.language, "Yours sincerely,")
