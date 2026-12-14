from __future__ import annotations

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from apps.billing.entitlements import has_premium_access
from apps.core.forms import BootstrapMixin

from .models import (
    AdditionalEntry,
    Certification,
    CV,
    CVLanguage,
    CVTemplate,
    CoverLetter,
    Education,
    Project,
    Reference,
    Skill,
    WorkExperience,
)

DATE_WIDGET = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


def set_template_choices(form: forms.ModelForm, user=None) -> None:
    templates = list(CVTemplate.objects.all())
    has_premium = has_premium_access(user)
    available = [
        template
        for template in templates
        if template.is_active and (has_premium or not template.is_premium)
    ]
    current_template = form.instance.template if form.instance.pk else None
    if current_template and not any(
        template.slug == current_template for template in available
    ):
        current = next(
            (template for template in templates if template.slug == current_template),
            None,
        )
        if current:
            available.append(current)
    form.fields["template"].choices = [
        (
            template.slug,
            (
                f"{template.name} (Premium access required)"
                if template.is_premium and not has_premium
                else template.name
            ),
        )
        for template in available
    ]
    if not has_premium and any(template.is_active and template.is_premium for template in templates):
        form.fields["template"].help_text = (
            "Premium layouts and AI tools require an active subscription. "
            "Free layouts, editing and PDF downloads remain available."
        )


class CVBaseForm(BootstrapMixin):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user or getattr(self.instance, "owner", None)

    def clean_title(self) -> str:
        return (self.cleaned_data.get("title") or "").strip() or "Untitled CV"

    def clean_target_role(self) -> str:
        return (self.cleaned_data.get("target_role") or "").strip()

    def clean_summary(self) -> str:
        return (self.cleaned_data.get("summary") or "").strip()

    def clean_template(self) -> str:
        template = self.cleaned_data["template"]
        template_row = CVTemplate.objects.filter(pk=template).first()
        if template_row and template_row.is_premium and not has_premium_access(self.user):
            current_template = self.instance.template if self.instance.pk else None
            if template != current_template:
                raise ValidationError(
                    "An active Premium subscription is required to select this layout."
                )
        return template


class CVCreateForm(CVBaseForm, forms.ModelForm):
    """Just enough to get a new document started."""

    class Meta:
        model = CV
        fields = ("title", "target_role", "template", "language")
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "e.g. Frontend Developer — Berlin",
                    "autofocus": True,
                    "autocomplete": "off",
                }
            ),
            "target_role": forms.TextInput(
                attrs={"placeholder": "e.g. Frontend Developer", "autocomplete": "off"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["title"].help_text = (
            "Only you see this name — pick something you recognise."
        )
        set_template_choices(self, self.user)


class CoverLetterForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CoverLetter
        fields = (
            "title",
            "application_name",
            "cv",
            "employer",
            "position",
            "vacancy_reference",
            "vacancy_url",
            "letter_date",
            "subject",
            "language",
            "template",
            "motivation",
            "skills_evidence",
            "employer_fit",
            "vacancy_text",
            "status",
        )
        widgets = {
            "letter_date": DATE_WIDGET,
            "motivation": forms.Textarea(
                attrs={"rows": 4, "spellcheck": "true", "maxlength": 2000}
            ),
            "skills_evidence": forms.Textarea(
                attrs={"rows": 5, "spellcheck": "true", "maxlength": 3000}
            ),
            "employer_fit": forms.Textarea(
                attrs={"rows": 4, "spellcheck": "true", "maxlength": 2000}
            ),
            "vacancy_text": forms.Textarea(
                attrs={"rows": 6, "spellcheck": "true", "maxlength": 8000}
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user or getattr(self.instance, "owner", None)
        self.fields["cv"].queryset = CV.objects.filter(owner=self.user).order_by(
            "-updated_at"
        )
        self.fields["cv"].required = False
        self.fields["cv"].empty_label = "No CV linked"
        self.fields["vacancy_text"].help_text = (
            "Paste vacancy details to extract keywords and optionally draft a "
            "tailored letter. Maximum 8,000 characters."
        )
        self.fields["application_name"].help_text = (
            "Use the same label for letters that belong to one job application."
        )

    def clean_title(self):
        return (self.cleaned_data.get("title") or "").strip() or "Untitled cover letter"

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("status") == CoverLetter.Status.READY:
            required_sections = ("motivation", "skills_evidence", "employer_fit")
            for name in required_sections:
                if not (cleaned_data.get(name) or "").strip():
                    self.add_error(name, "Complete this section before marking the letter ready.")
        return cleaned_data


class CVForm(CVBaseForm, forms.ModelForm):
    """Editor form for the document shell."""

    class Meta:
        model = CV
        fields = (
            "title",
            "target_role",
            "language",
            "template",
            "primary_color",
            "accent_color",
            "font_family",
            "chronology",
            "summary",
        )
        widgets = {
            "title": forms.TextInput(attrs={"autocomplete": "off"}),
            "target_role": forms.TextInput(
                attrs={
                    "placeholder": "e.g. Frontend Developer",
                    "autocomplete": "off",
                    "data-preview": "role",
                }
            ),
            "summary": forms.Textarea(
                attrs={
                    "rows": 7,
                    "placeholder": (
                        "Frontend developer with five years of experience building "
                        "accessible, fast web apps. I enjoy turning complex workflows "
                        "into simple interfaces and I am looking for a product team "
                        "where I can grow."
                    ),
                    "data-preview": "summary",
                    "data-preview-counter": "summary",
                }
            ),
            "primary_color": forms.ColorInput(attrs={"class": "form-control-color"}),
            "accent_color": forms.ColorInput(attrs={"class": "form-control-color"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["summary"].widget.attrs.setdefault("maxlength", 1500)
        set_template_choices(self, self.user)


class CVSettingsForm(CVBaseForm, forms.ModelForm):
    """The document shell as edited inside the live builder (autosaved)."""

    class Meta:
        model = CV
        fields = (
            "title",
            "target_role",
            "template",
            "language",
            "primary_color",
            "accent_color",
            "font_family",
            "chronology",
        )
        widgets = {
            "title": forms.TextInput(attrs={"autocomplete": "off"}),
            "target_role": forms.TextInput(
                attrs={
                    "placeholder": "e.g. Frontend Developer",
                    "autocomplete": "off",
                    "data-preview": "role",
                }
            ),
            "primary_color": forms.ColorInput(attrs={"class": "form-control-color"}),
            "accent_color": forms.ColorInput(attrs={"class": "form-control-color"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A blank title autosaves as "Untitled CV" instead of failing the save.
        self.fields["title"].required = False
        self.fields["title"].help_text = (
            "Only you see this name — pick something you recognise."
        )
        set_template_choices(self, self.user)


class CVSummaryForm(CVBaseForm, forms.ModelForm):
    """Professional summary as its own autosave step."""

    class Meta:
        model = CV
        fields = ("summary",)
        widgets = {
            "summary": forms.Textarea(
                attrs={
                    "rows": 8,
                    "placeholder": (
                        "Frontend developer with five years of experience building "
                        "accessible, fast web apps. I enjoy turning complex workflows "
                        "into simple interfaces and I am looking for a product team "
                        "where I can grow."
                    ),
                    "data-preview": "summary",
                    "data-preview-counter": "summary",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["summary"].widget.attrs.setdefault("maxlength", 1500)


class PersonalDetailsForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CV
        fields = ("first_name", "last_name", "email", "phone", "address", "photo")
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel"}),
            "address": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Rr. Mother Teresa 10\n10000 Pristina\nKosovo",
                }
            ),
        }

    def clean_first_name(self) -> str:
        return (self.cleaned_data.get("first_name") or "").strip()

    def clean_last_name(self) -> str:
        return (self.cleaned_data.get("last_name") or "").strip()

    def clean_address(self) -> str:
        return (self.cleaned_data.get("address") or "").strip()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["photo"].widget.attrs.setdefault("accept", "image/*")

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        limit = getattr(settings, "CV_PHOTO_MAX_UPLOAD_SIZE", 5 * 1024 * 1024)
        if photo and getattr(photo, "size", 0) > limit:
            raise ValidationError(f"Photos must be {limit // (1024 * 1024)} MB or smaller.")
        return photo


# ---------------------------------------------------------------------------
# Repeatable Europass sections
# ---------------------------------------------------------------------------


class WorkExperienceForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = WorkExperience
        fields = (
            "designation",
            "company",
            "location",
            "start_date",
            "end_date",
            "is_current",
            "responsibilities",
        )
        widgets = {
            "designation": forms.TextInput(attrs={"placeholder": "Frontend Developer"}),
            "company": forms.TextInput(attrs={"placeholder": "Acme GmbH"}),
            "location": forms.TextInput(attrs={"placeholder": "Berlin, Germany"}),
            "start_date": DATE_WIDGET,
            "end_date": DATE_WIDGET,
            "responsibilities": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": (
                        "Built the design system used by 4 product teams.\n"
                        "Cut page load time by 40% through code splitting."
                    ),
                }
            ),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_current"):
            cleaned["end_date"] = None
        return cleaned


class EducationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Education
        fields = (
            "degree",
            "institution",
            "location",
            "start_date",
            "end_date",
            "is_current",
            "grade",
        )
        widgets = {
            "degree": forms.TextInput(attrs={"placeholder": "BSc Computer Science"}),
            "institution": forms.TextInput(attrs={"placeholder": "University of Pristina"}),
            "location": forms.TextInput(attrs={"placeholder": "Pristina, Kosovo"}),
            "start_date": DATE_WIDGET,
            "end_date": DATE_WIDGET,
            "grade": forms.TextInput(attrs={"placeholder": "GPA 3.8 / First class"}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_current"):
            cleaned["end_date"] = None
        return cleaned


class SkillForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Skill
        fields = ("name", "category", "level")
        widgets = {
            "name": forms.TextInput(
                attrs={"placeholder": "e.g. Python, Figma, stakeholder management"}
            )
        }

    def clean_name(self) -> str:
        return (self.cleaned_data.get("name") or "").strip()


class CVLanguageForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CVLanguage
        fields = ("name", "level", "certificate")
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "English"}),
            "certificate": forms.TextInput(attrs={"placeholder": "IELTS 7.5 (2024)"}),
        }

    def clean_name(self) -> str:
        return (self.cleaned_data.get("name") or "").strip()


class ProjectForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = ("title", "description", "url", "start_date", "end_date")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Open-source CV builder"}),
            "description": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "What it does, what you built and the result.",
                }
            ),
            "url": forms.URLInput(attrs={"placeholder": "https://github.com/…"}),
            "start_date": DATE_WIDGET,
            "end_date": DATE_WIDGET,
        }


class CertificationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Certification
        fields = ("name", "issuer", "issue_date", "url")
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "AWS Certified Developer"}),
            "issuer": forms.TextInput(attrs={"placeholder": "Amazon Web Services"}),
            "issue_date": DATE_WIDGET,
            "url": forms.URLInput(attrs={"placeholder": "https://…"}),
        }


class ReferenceForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Reference
        fields = ("name", "job_title", "company", "email", "phone", "relationship")
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Full name"}),
            "job_title": forms.TextInput(attrs={"placeholder": "Engineering Manager"}),
            "company": forms.TextInput(attrs={"placeholder": "Acme GmbH"}),
            "email": forms.EmailInput(attrs={"placeholder": "jane@example.com"}),
            "phone": forms.TextInput(attrs={"placeholder": "+49 30 1234"}),
            "relationship": forms.TextInput(attrs={"placeholder": "Direct manager at Acme"}),
        }


class AdditionalEntryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = AdditionalEntry
        fields = ("category", "title", "description")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Employee of the year"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_title(self) -> str:
        return (self.cleaned_data.get("title") or "").strip()
