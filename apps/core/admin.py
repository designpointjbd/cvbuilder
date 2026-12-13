from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html

from .models import SiteSettings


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
