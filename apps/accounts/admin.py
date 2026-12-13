from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import UserCreationForm
from django.utils.translation import gettext_lazy as _

from apps.core.models import UserActivity

from .models import User


class UserActivityInline(admin.TabularInline):
    model = UserActivity
    extra = 0
    can_delete = False
    fields = ("created_at", "event", "cv")
    readonly_fields = ("created_at", "event", "cv")
    ordering = ("-created_at",)

    def has_add_permission(self, request, obj=None) -> bool:
        return False


class AdminUserCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("email", "first_name", "last_name")


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    add_form = AdminUserCreateForm
    inlines = (UserActivityInline,)
    model = User
    ordering = ("email",)
    list_display = (
        "email",
        "first_name",
        "last_name",
        "country",
        "is_staff",
        "is_active",
        "date_joined",
    )
    list_filter = ("is_staff", "is_superuser", "is_active", "country", "groups")
    search_fields = ("email", "first_name", "last_name", "phone")
    readonly_fields = (
        "date_joined",
        "last_login",
        "created_at",
        "updated_at",
        "terms_accepted_at",
        "ai_data_sharing_consent_at",
    )

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "phone", "headline", "country", "avatar")}),
        (
            _("AI preferences"),
            {"fields": ("ai_mode", "ai_data_sharing_consent_at")},
        ),
        (_("Permissions"), {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        (_("Important dates"), {"fields": ("last_login", "date_joined", "terms_accepted_at", "created_at", "updated_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "first_name", "last_name", "password1", "password2"),
            },
        ),
    )

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = self.add_form
        return super().get_form(request, obj, **kwargs)
