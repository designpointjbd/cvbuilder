from __future__ import annotations

from django import forms
from django.conf import settings
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.safestring import mark_safe

from apps.core.forms import BootstrapMixin

from .models import (
    MasterProfile,
    ProfileAdditionalEntry,
    ProfileCertification,
    ProfileEducation,
    ProfileLanguage,
    ProfileProject,
    ProfileSkill,
    ProfileWorkExperience,
    User,
)


PROFILE_DATE_WIDGET = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class MasterProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = MasterProfile
        fields = (
            "about_me",
            "career_interests",
            "nationality",
            "birthplace",
            "address",
            "work_authorization",
            "website",
            "linkedin_url",
            "github_url",
            "driving_licences",
            "hobbies",
        )
        widgets = {
            "about_me": forms.Textarea(attrs={"rows": 5}),
            "career_interests": forms.Textarea(attrs={"rows": 3}),
            "address": forms.Textarea(attrs={"rows": 3}),
            "hobbies": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_about_me(self) -> str:
        return (self.cleaned_data.get("about_me") or "").strip()

    def clean_career_interests(self) -> str:
        return (self.cleaned_data.get("career_interests") or "").strip()


class ProfileWorkExperienceForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileWorkExperience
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
            "start_date": PROFILE_DATE_WIDGET,
            "end_date": PROFILE_DATE_WIDGET,
            "responsibilities": forms.Textarea(attrs={"rows": 5}),
        }


class ProfileEducationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileEducation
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
            "start_date": PROFILE_DATE_WIDGET,
            "end_date": PROFILE_DATE_WIDGET,
        }


class ProfileSkillForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileSkill
        fields = ("name", "category", "level")


class ProfileLanguageForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileLanguage
        fields = ("name", "level", "certificate")


class ProfileProjectForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileProject
        fields = ("title", "description", "url", "start_date", "end_date")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "start_date": PROFILE_DATE_WIDGET,
            "end_date": PROFILE_DATE_WIDGET,
        }


class ProfileCertificationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileCertification
        fields = ("name", "issuer", "issue_date", "url")
        widgets = {"issue_date": PROFILE_DATE_WIDGET}


class ProfileAdditionalEntryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ProfileAdditionalEntry
        fields = ("category", "title", "description", "date", "url")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "date": PROFILE_DATE_WIDGET,
        }


class SignUpForm(BootstrapMixin, UserCreationForm):
    first_name = forms.CharField(
        max_length=150,
        label="First name",
        widget=forms.TextInput(attrs={"autocomplete": "given-name", "placeholder": "Ana"}),
    )
    last_name = forms.CharField(
        max_length=150,
        label="Last name",
        widget=forms.TextInput(attrs={"autocomplete": "family-name", "placeholder": "Kovač"}),
    )
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com", "autofocus": True}
        ),
    )
    accept_terms = forms.BooleanField(
        label="Terms",
        error_messages={
            "required": "Please accept the Terms of Service and Privacy Policy to continue."
        },
    )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["accept_terms"].label = mark_safe(
            'I agree to the <a href="{}" target="_blank" rel="noopener">Terms of Service</a> '
            'and <a href="{}" target="_blank" rel="noopener">Privacy Policy</a>.'.format(
                reverse_lazy("core:terms"), reverse_lazy("core:privacy")
            )
        )
        self.fields["password1"].label = "Password"
        self.fields["password2"].label = "Confirm password"
        self.fields["password1"].widget.attrs.update(
            {"autocomplete": "new-password", "placeholder": "At least 10 characters"}
        )
        self.fields["password2"].widget.attrs.update(
            {"autocomplete": "new-password", "placeholder": "Repeat your password"}
        )

    # -- Cleaning -----------------------------------------------------------
    def clean_email(self) -> str:
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists. Try logging in instead.")
        return email

    def clean_first_name(self) -> str:
        return (self.cleaned_data.get("first_name") or "").strip()

    def clean_last_name(self) -> str:
        return (self.cleaned_data.get("last_name") or "").strip()

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.terms_accepted_at = timezone.now()
        if commit:
            user.save()
        return user


class LoginForm(BootstrapMixin, AuthenticationForm):
    username = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com", "autofocus": True}
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "placeholder": "Your password"}
        ),
    )

    error_messages = {
        "invalid_login": "We couldn't sign you in with that email and password. Please try again.",
        "inactive": "This account is inactive. Please contact support.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email address"


class ProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone", "headline", "country", "avatar")
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "phone": forms.TextInput(
                attrs={"autocomplete": "tel", "placeholder": "+383 44 123 456"}
            ),
            "headline": forms.TextInput(
                attrs={"placeholder": "e.g. Frontend developer · 5 years"}
            ),
        }

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if avatar and getattr(avatar, "size", 0) > settings.AVATAR_MAX_UPLOAD_SIZE:
            limit_mb = settings.AVATAR_MAX_UPLOAD_SIZE // (1024 * 1024)
            raise ValidationError(f"Profile photos must be {limit_mb} MB or smaller.")
        return avatar

    def clean_first_name(self) -> str:
        return (self.cleaned_data.get("first_name") or "").strip()

    def clean_last_name(self) -> str:
        return (self.cleaned_data.get("last_name") or "").strip()


class StyledAuthenticationForm(LoginForm):
    """Alias kept for clarity in views."""


class StyledSetPasswordForm(BootstrapMixin, SetPasswordForm):
    pass


class StyledPasswordChangeForm(BootstrapMixin, PasswordChangeForm):
    pass


class StyledPasswordResetForm(BootstrapMixin, PasswordResetForm):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com", "autofocus": True}
        ),
    )
