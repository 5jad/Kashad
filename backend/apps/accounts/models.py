from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower

from apps.core.models import BaseModel


class Role(models.TextChoices):
    PROGRAMMER = "programmer", "مبرمج"
    CLIENT = "client", "صاحب مشروع / شركة"
    REVIEWER = "reviewer", "مشرف / مراجع"
    ADMIN = "admin", "إدارة"


# Roles a user may give themselves. Reviewer and admin are granted by the administration only.
SELF_SERVICE_ROLES = {Role.PROGRAMMER, Role.CLIENT}


class Language(models.TextChoices):
    AR = "ar", "العربية"
    EN = "en", "English"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra):
        if not email:
            raise ValueError("email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email: str, password: str | None = None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self._create_user(email, password, **extra)

    def get_by_natural_key(self, email: str):
        return self.get(email__iexact=email)


class User(BaseModel, AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=32, blank=True)
    preferred_language = models.CharField(max_length=2, choices=Language, default=Language.AR)
    email_verified_at = models.DateTimeField(null=True, blank=True)

    # Roles. One account can hold several (e.g. a trusted programmer who also reviews).
    is_programmer = models.BooleanField(default=False)
    is_client = models.BooleanField(default=False)
    is_reviewer = models.BooleanField(default=False)  # granted by the administration only

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)  # = administration role

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="user_email_ci_unique")]

    def __str__(self) -> str:
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.lower().strip()
        super().save(*args, **kwargs)

    @property
    def roles(self) -> list[str]:
        flags = {
            Role.PROGRAMMER: self.is_programmer,
            Role.CLIENT: self.is_client,
            Role.REVIEWER: self.is_reviewer,
            Role.ADMIN: self.is_staff,
        }
        return [role.value for role, on in flags.items() if on]

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def grant_role(self, role: str) -> None:
        field = {
            Role.PROGRAMMER: "is_programmer",
            Role.CLIENT: "is_client",
            Role.REVIEWER: "is_reviewer",
            Role.ADMIN: "is_staff",
        }[Role(role)]
        setattr(self, field, True)
