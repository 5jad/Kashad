from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ("-created_at",)
    list_display = (
        "email",
        "full_name",
        "is_programmer",
        "is_client",
        "is_reviewer",
        "is_staff",
        "is_active",
    )
    list_filter = ("is_programmer", "is_client", "is_reviewer", "is_staff", "is_active")
    search_fields = ("email", "full_name", "phone")
    readonly_fields = ("created_at", "updated_at", "last_login")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("البيانات", {"fields": ("full_name", "phone", "preferred_language", "email_verified_at")}),
        ("الأدوار", {"fields": ("is_programmer", "is_client", "is_reviewer", "is_staff", "is_superuser")}),
        ("الحالة", {"fields": ("is_active", "last_login", "created_at", "updated_at")}),
        ("صلاحيات Django", {"classes": ("collapse",), "fields": ("groups", "user_permissions")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "full_name", "password1", "password2")}),
    )
