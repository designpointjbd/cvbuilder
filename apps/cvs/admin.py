from django.contrib import admin

from .models import (
    AdditionalEntry,
    Certification,
    CV,
    CVTemplate,
    CVLanguage,
    CoverLetter,
    Education,
    Project,
    Reference,
    Skill,
    WorkExperience,
)


@admin.register(CVTemplate)
class CVTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_premium", "is_active", "preview_thumb", "updated_at")
    list_filter = ("is_premium", "is_active")
    search_fields = ("name", "description", "slug")
    readonly_fields = ("slug", "updated_at", "preview_thumb")
    fields = (
        "slug",
        "name",
        "description",
        ("preview_image", "preview_thumb"),
        "is_premium",
        "is_active",
        "updated_at",
    )

    @admin.display(description="Preview")
    def preview_thumb(self, obj):
        if obj and obj.preview_image:
            return format_html(
                '<img src="{}" alt="{} preview" style="max-height:120px;max-width:90px;border-radius:6px;object-fit:cover;border:1px solid #d1d5db;">',
                obj.preview_image.url,
                obj.name,
            )
        return "No preview image."

    def has_add_permission(self, request) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(CV)
class CVAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "template_name", "language", "completion", "updated_at")
    list_filter = ("template", "language", "created_at")
    search_fields = ("title", "target_role", "summary", "owner__email", "first_name", "last_name")
    autocomplete_fields = ("owner",)
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "updated_at"
    list_select_related = ("owner",)
    ordering = ("-updated_at",)

    fieldsets = (
        (None, {"fields": ("owner", "title", "target_role", "summary")}),
        (
            "Personal details",
            {"fields": ("first_name", "last_name", "email", "phone", "address", "photo")},
        ),
        ("Presentation", {"fields": ("template", "language")}),
        ("Metadata", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )


@admin.register(CoverLetter)
class CoverLetterAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "employer", "position", "status", "updated_at")
    list_filter = ("status", "language", "template", "created_at")
    search_fields = ("title", "application_name", "employer", "position", "owner__email")
    readonly_fields = ("keywords", "created_at", "updated_at")
    autocomplete_fields = ("owner", "cv")
    list_select_related = ("owner", "cv")


class SectionAdmin(admin.ModelAdmin):
    autocomplete_fields = ("cv",)
    list_select_related = ("cv",)
    readonly_fields = ("created_at", "updated_at")
    ordering = ("-pk",)


@admin.register(WorkExperience)
class WorkExperienceAdmin(SectionAdmin):
    list_display = ("designation", "company", "cv", "start_date", "end_date", "is_current")
    list_filter = ("is_current", "start_date")
    search_fields = ("designation", "company", "cv__title", "cv__owner__email")


@admin.register(Education)
class EducationAdmin(SectionAdmin):
    list_display = ("degree", "institution", "cv", "start_date", "end_date", "grade")
    list_filter = ("is_current", "start_date")
    search_fields = ("degree", "institution", "cv__title", "cv__owner__email")


@admin.register(Skill)
class SkillAdmin(SectionAdmin):
    list_display = ("name", "category", "level", "cv")
    list_filter = ("category", "level")
    search_fields = ("name", "cv__title", "cv__owner__email")


@admin.register(CVLanguage)
class CVLanguageAdmin(SectionAdmin):
    list_display = ("name", "level", "certificate", "cv")
    list_filter = ("level",)
    search_fields = ("name", "cv__title", "cv__owner__email")


@admin.register(Project)
class ProjectAdmin(SectionAdmin):
    list_display = ("title", "cv", "start_date", "end_date")
    search_fields = ("title", "description", "cv__title", "cv__owner__email")


@admin.register(Certification)
class CertificationAdmin(SectionAdmin):
    list_display = ("name", "issuer", "cv", "issue_date")
    list_filter = ("issue_date",)
    search_fields = ("name", "issuer", "cv__title", "cv__owner__email")


@admin.register(Reference)
class ReferenceAdmin(SectionAdmin):
    list_display = ("name", "job_title", "company", "cv")
    search_fields = ("name", "company", "cv__title", "cv__owner__email")


@admin.register(AdditionalEntry)
class AdditionalEntryAdmin(SectionAdmin):
    list_display = ("title", "category", "cv")
    list_filter = ("category",)
    search_fields = ("title", "description", "cv__title", "cv__owner__email")
