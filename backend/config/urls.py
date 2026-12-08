from django.contrib import admin
from django.urls import path

from apps.api import api

admin.site.site_header = "KASHAD — الإدارة"
admin.site.site_title = "KASHAD"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", api.urls),
]
