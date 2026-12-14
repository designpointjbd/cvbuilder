from django import forms
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html

from .models import AISettings, SitePage, SitePageBlock, SiteSettings, UserActivity


class AISettingsAdminForm(forms.ModelForm):
    groq_model = forms.CharField(
        required=False,
        initial=AISettings.GROQ_DEFAULT_MODEL,
    )
    gemini_model = forms.CharField(
        required=False,
        initial=AISettings.GEMINI_DEFAULT_MODEL,
    )
    deepseek_model = forms.CharField(
        required=False,
        initial=AISettings.DEEPSEEK_DEFAULT_MODEL,
    )
    api_key = forms.CharField(
        required=False,
        label="API key",
        widget=forms.PasswordInput(
            render_value=False,
            attrs={"autocomplete": "new-password"},
        ),
        help_text=(
            "Leave blank to keep the current key. Enter a new value to replace it. "
            "The key is stored in the application database; restrict database and backup access."
        ),
    )
    clear_api_key = forms.BooleanField(
        required=False,
        label="Clear stored API key",
    )
    groq_api_key = forms.CharField(
        required=False,
        label="Groq API key",
        widget=forms.PasswordInput(
            render_value=False,
            attrs={"autocomplete": "new-password"},
        ),
        help_text=(
            "Add or replace the key starting with gsk_. "
            "Leave blank to keep the existing Groq key."
        ),
    )
    clear_groq_api_key = forms.BooleanField(
        required=False,
        label="Clear stored Groq API key",
    )
    gemini_api_key = forms.CharField(
        required=False,
        label="Google Gemini API key",
        widget=forms.PasswordInput(
            render_value=False,
            attrs={"autocomplete": "new-password"},
        ),
        help_text=(
            "Add or replace the Gemini API key from Google AI Studio. "
            "Leave blank to keep the existing Gemini key."
        ),
    )
    clear_gemini_api_key = forms.BooleanField(
        required=False,
        label="Clear stored Gemini API key",
    )
    deepseek_api_key = forms.CharField(
        required=False,
        label="DeepSeek API key",
        widget=forms.PasswordInput(
            render_value=False,
            attrs={"autocomplete": "new-password"},
        ),
        help_text=(
            "Add or replace the DeepSeek API key. "
            "Leave blank to keep the existing DeepSeek key."
        ),
    )
    clear_deepseek_api_key = forms.BooleanField(
        required=False,
        label="Clear stored DeepSeek API key",
    )

    class Meta:
        model = AISettings
        fields = (
            "enabled",
            "provider",
            "groq_api_key",
            "groq_model",
            "gemini_api_key",
            "gemini_model",
            "deepseek_api_key",
            "deepseek_model",
            "api_url",
            "model",
            "api_key",
        )

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data["groq_model"] = (
            cleaned_data.get("groq_model") or AISettings.GROQ_DEFAULT_MODEL
        )
        cleaned_data["gemini_model"] = (
            cleaned_data.get("gemini_model") or AISettings.GEMINI_DEFAULT_MODEL
        )
        cleaned_data["deepseek_model"] = (
            cleaned_data.get("deepseek_model") or AISettings.DEEPSEEK_DEFAULT_MODEL
        )
        if cleaned_data.get("clear_api_key"):
            cleaned_data["api_key"] = ""
        elif not cleaned_data.get("api_key"):
            cleaned_data["api_key"] = self.instance.api_key or ""
        if cleaned_data.get("clear_groq_api_key"):
            cleaned_data["groq_api_key"] = ""
        elif not cleaned_data.get("groq_api_key"):
            cleaned_data["groq_api_key"] = self.instance.groq_api_key or ""
        if cleaned_data.get("clear_gemini_api_key"):
            cleaned_data["gemini_api_key"] = ""
        elif not cleaned_data.get("gemini_api_key"):
            cleaned_data["gemini_api_key"] = self.instance.gemini_api_key or ""
        if cleaned_data.get("clear_deepseek_api_key"):
            cleaned_data["deepseek_api_key"] = ""
        elif not cleaned_data.get("deepseek_api_key"):
            cleaned_data["deepseek_api_key"] = self.instance.deepseek_api_key or ""
        return cleaned_data


class SitePageBlockInline(admin.StackedInline):
    model = SitePageBlock
    extra = 0
    ordering = ("sort_order", "id")
    fields = (
        ("block_type", "icon", "sort_order", "is_published"),
        "heading",
        "body",
        ("image", "image_alt"),
        "image_preview",
    )
    readonly_fields = ("image_preview",)

    @admin.display(description="Current image")
    def image_preview(self, obj):
        if obj and obj.image:
            return format_html(
                '<img src="{}" alt="{}" style="max-height:96px;max-width:220px;border-radius:8px;object-fit:cover;border:1px solid #d1d5db;">',
                obj.image.url,
                obj.image_alt or obj.heading,
            )
        return "No image uploaded." 


@admin.register(AISettings)
class AISettingsAdmin(admin.ModelAdmin):
    form = AISettingsAdminForm
    change_form_template = "admin/core_aisettings_change_form.html"
    fields = (
        "enabled",
        "provider",
        "groq_api_key",
        "clear_groq_api_key",
        "groq_model",
        "has_groq_api_key",
        "gemini_api_key",
        "clear_gemini_api_key",
        "gemini_model",
        "has_gemini_api_key",
        "deepseek_api_key",
        "clear_deepseek_api_key",
        "deepseek_model",
        "has_deepseek_api_key",
        "api_url",
        "model",
        "api_key",
        "clear_api_key",
        "has_api_key",
        "updated_at",
    )
    readonly_fields = (
        "has_api_key",
        "has_groq_api_key",
        "has_gemini_api_key",
        "has_deepseek_api_key",
        "updated_at",
    )

    def has_add_permission(self, request) -> bool:
        return False

    def has_view_permission(self, request, obj=None) -> bool:
        return request.user.is_superuser

    def has_module_permission(self, request) -> bool:
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None) -> bool:
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def changelist_view(self, request, extra_context=None):
        obj = AISettings.load()
        return redirect(reverse("admin:core_aisettings_change", args=[obj.pk]))

    @admin.display(boolean=True, description="API key configured")
    def has_api_key(self, obj) -> bool:
        return bool(obj and obj.api_key)

    @admin.display(boolean=True, description="Groq API key configured")
    def has_groq_api_key(self, obj) -> bool:
        return bool(obj and obj.groq_api_key)

    @admin.display(boolean=True, description="Gemini API key configured")
    def has_gemini_api_key(self, obj) -> bool:
        return bool(obj and obj.gemini_api_key)

    @admin.display(boolean=True, description="DeepSeek API key configured")
    def has_deepseek_api_key(self, obj) -> bool:
        return bool(obj and obj.deepseek_api_key)


@admin.register(SitePage)
class SitePageAdmin(admin.ModelAdmin):
    list_display = ("slug", "heading", "is_published", "updated_at")
    list_filter = ("is_published",)
    search_fields = ("title", "heading", "intro")
    readonly_fields = ("slug", "updated_at")
    inlines = (SitePageBlockInline,)
    fieldsets = (
        (None, {"fields": ("slug", "title", "eyebrow", "heading", "intro", "is_published")}),
        (
            "Homepage sections",
            {
                "fields": (
                    "feature_heading",
                    "feature_intro",
                    "steps_heading",
                    "steps_intro",
                    "cta_heading",
                    "cta_intro",
                ),
                "classes": ("collapse",),
            },
        ),
        ("Search appearance", {"fields": ("seo_description", "updated_at")}),
    )

    def has_add_permission(self, request) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def save_related(self, request, form, formsets, change) -> None:
        super().save_related(request, form, formsets, change)
        form.instance.save(update_fields=("updated_at",))


@admin.register(UserActivity)
class UserActivityAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "event", "cv")
    list_filter = ("event", "created_at")
    search_fields = ("user__email", "user__first_name", "user__last_name", "cv__title")
    readonly_fields = ("user", "cv", "event", "created_at")
    date_hierarchy = "created_at"
    list_select_related = ("user", "cv")
    ordering = ("-created_at",)

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    list_display = ("site_name", "contact_email", "registration_open", "maintenance_mode", "updated_at")
    readonly_fields = ("updated_at", "logo_preview", "favicon_preview")

    fieldsets = (
        (
            "Branding",
            {
                "fields": (
                    "site_name",
                    "tagline",
                    "meta_description",
                    ("logo", "logo_preview"),
                    ("favicon", "favicon_preview"),
                )
            },
        ),
        (
            "Theme",
            {
                "fields": ("primary_color", "accent_color"),
                "description": "Colours are applied instantly across the site and auth screens.",
            },
        ),
        (
            "Contact details",
            {"fields": ("contact_email", "contact_phone", "contact_address", "footer_text")},
        ),
        (
            "Social links",
            {
                "classes": ("collapse",),
                "fields": (
                    "social_linkedin",
                    "social_x",
                    "social_facebook",
                    "social_instagram",
                    "social_github",
                ),
            },
        ),
        (
            "Features & availability",
            {
                "fields": (
                    "registration_open",
                    "maintenance_mode",
                    "maintenance_message",
                )
            },
        ),
        ("Metadata", {"fields": ("updated_at",), "classes": ("collapse",)}),
    )

    # -- Singleton behaviour ------------------------------------------------
    def has_add_permission(self, request) -> bool:
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def changelist_view(self, request, extra_context=None):
        obj = SiteSettings.load()
        return redirect(reverse("admin:core_sitesettings_change", args=[obj.pk]))

    # -- Previews ------------------------------------------------------------
    @admin.display(description="Current logo")
    def logo_preview(self, obj):
        if obj and obj.logo:
            return format_html(
                '<img src="{}" alt="Logo" style="max-height:48px;border-radius:6px">',
                obj.logo.url,
            )
        return "No logo uploaded (the built-in mark is used)."

    @admin.display(description="Current favicon")
    def favicon_preview(self, obj):
        if obj and obj.favicon:
            return format_html(
                '<img src="{}" alt="Favicon" style="max-height:32px;border-radius:4px">',
                obj.favicon.url,
            )
        return "No favicon uploaded (the built-in icon is used)."
