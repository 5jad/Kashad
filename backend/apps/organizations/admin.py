from django.contrib import admin

from .models import Organization, OrganizationMember


class MemberInline(admin.TabularInline):
    model = OrganizationMember
    extra = 0
    raw_id_fields = ("user",)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "sector", "city", "verified_at")
    list_filter = ("kind",)
    search_fields = ("name", "sector", "memberships__user__email")
    readonly_fields = ("verified_at", "verified_by", "created_at")
    inlines = [MemberInline]
