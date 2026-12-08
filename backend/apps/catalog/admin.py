from django.contrib import admin

from .models import Technology


@admin.register(Technology)
class TechnologyAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "category", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("name", "slug")  # used by autocomplete_fields
    prepopulated_fields = {"slug": ("name",)}
