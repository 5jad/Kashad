from django.db import models

from apps.core.models import BaseModel


class TechCategory(models.TextChoices):
    FRONTEND = "frontend", "واجهات"
    BACKEND = "backend", "باك إند"
    MOBILE = "mobile", "موبايل"
    DATABASE = "database", "قواعد بيانات"
    DEVOPS = "devops", "DevOps"
    DATA = "data", "بيانات وذكاء اصطناعي"
    TOOLS = "tools", "أدوات"


class Technology(BaseModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=60, unique=True)
    category = models.CharField(max_length=20, choices=TechCategory)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "name"]
        verbose_name_plural = "technologies"

    def __str__(self) -> str:
        return self.name
