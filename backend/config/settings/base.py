"""Shared settings. Every value that differs between machines comes from the environment."""

from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

SECRET_KEY = env("SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "channels",
    "apps.core",
    "apps.accounts",
    "apps.catalog",
    "apps.profiles",
    "apps.organizations",
    "apps.assessments",
    "apps.projects",
    "apps.execution",
    "apps.progress",
    "apps.notifications",
    "apps.quality",
    "apps.disputes",
    "apps.ai",
    "apps.tracks",
    "apps.hiring",
    "apps.payments",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://kashad:kashad@localhost:5432/kashad"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [REDIS_URL]},
    }
}

# --- Auth -------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions are shared between kashad.xxx (frontend) and api.kashad.xxx through the cookie domain.
SESSION_COOKIE_DOMAIN = env("COOKIE_DOMAIN", default=None)
CSRF_COOKIE_DOMAIN = SESSION_COOKIE_DOMAIN
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["http://localhost:3000"])

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:3000"])
CORS_ALLOW_CREDENTIALS = True

# Cloudflare Turnstile: empty secret = verification skipped (local development only).
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="")

# Login throttling (per IP + email).
LOGIN_RATE_LIMIT = env.int("LOGIN_RATE_LIMIT", default=10)
LOGIN_RATE_WINDOW_SECONDS = env.int("LOGIN_RATE_WINDOW_SECONDS", default=15 * 60)

# --- i18n -------------------------------------------------------------------
LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
TIME_ZONE = "Asia/Baghdad"
USE_I18N = True
USE_TZ = True

# --- Files ------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

R2_BUCKET = env("R2_BUCKET", default="")
if R2_BUCKET:
    _default_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": R2_BUCKET,
            "endpoint_url": env("R2_ENDPOINT_URL"),
            "access_key": env("R2_ACCESS_KEY_ID"),
            "secret_key": env("R2_SECRET_ACCESS_KEY"),
            "region_name": "auto",
            "default_acl": None,
            "querystring_auth": True,
            "querystring_expire": 600,
            "file_overwrite": False,
        },
    }
else:
    _default_storage = {"BACKEND": "django.core.files.storage.FileSystemStorage"}

STORAGES = {
    "default": _default_storage,
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Celery -----------------------------------------------------------------
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE: dict = {
    "engagements-expire": {"task": "apps.hiring.tasks.expire_engagements", "schedule": 60 * 60},
    "priority-queue": {"task": "apps.payments.tasks.promote_priority_queue", "schedule": 60 * 60},
    "hire-fees-overdue": {
        "task": "apps.hiring.tasks.remind_overdue_fees",
        "schedule": crontab(hour=9, minute=0),
    },
    "projects-auto-accept": {"task": "apps.progress.tasks.auto_accept", "schedule": 60 * 60},
    "projects-close-warranty": {"task": "apps.progress.tasks.close_warranty", "schedule": 60 * 60},
    "deadlines-scan": {"task": "apps.execution.tasks.scan_deadlines", "schedule": crontab(hour=8, minute=0)},
    "metrics-snapshot": {
        "task": "apps.quality.tasks.snapshot_metrics",
        "schedule": crontab(hour=23, minute=50),
    },
    "notifications-digest": {
        "task": "apps.notifications.tasks.daily_digest",
        "schedule": crontab(hour=18, minute=0),
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}

# --- Assessments ------------------------------------------------------------
ASSESSMENT_PASS_MARK = env.int("ASSESSMENT_PASS_MARK", default=60)  # score out of 100
ASSESSMENT_RETRY_DAYS = env.int("ASSESSMENT_RETRY_DAYS", default=14)  # after a fail or an expired attempt

# --- GitHub App --------------------------------------------------------------
# Everything GitHub-related stays off until these are set on the server.
# The private key is given either inline (PEM, "\n" allowed) or as a file path; never commit it.
# Claude (design §9.2). Without a key every AI feature is off and the rest of the platform works.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
AI_REVIEW_MODEL = env("AI_REVIEW_MODEL", default="claude-sonnet-5-5")
AI_ASSISTANT_MODEL = env("AI_ASSISTANT_MODEL", default="claude-haiku-5-5")
AI_PRICING_MODEL = env("AI_PRICING_MODEL", default="claude-haiku-5-5")
AI_ASSISTANT_DAILY_LIMIT = env.int("AI_ASSISTANT_DAILY_LIMIT", default=30)
AI_FAKE = env.bool("AI_FAKE", default=False)  # local development only, needs DEBUG

# Encrypts payout destinations (wallet numbers, IBANs). A Fernet key; if empty one is derived from
# SECRET_KEY, so rotating SECRET_KEY without setting this makes old destinations unreadable.
PAYOUT_ENCRYPTION_KEY = env("PAYOUT_ENCRYPTION_KEY", default="")

GITHUB_APP_ID = env("GITHUB_APP_ID", default="")
GITHUB_APP_INSTALLATION_ID = env("GITHUB_APP_INSTALLATION_ID", default="")
GITHUB_APP_PRIVATE_KEY = env("GITHUB_APP_PRIVATE_KEY", default="").replace("\\n", "\n")
GITHUB_APP_PRIVATE_KEY_PATH = env("GITHUB_APP_PRIVATE_KEY_PATH", default="")
GITHUB_ORG = env("GITHUB_ORG", default="")
GITHUB_TEMPLATE_REPO = env("GITHUB_TEMPLATE_REPO", default="")  # "owner/name", optional
GITHUB_WEBHOOK_SECRET = env("GITHUB_WEBHOOK_SECRET", default="")

# --- Project closing -----------------------------------------------------------
ACCEPT_DAYS = env.int("ACCEPT_DAYS", default=7)  # client silence after delivery counts as acceptance
WARRANTY_DAYS = env.int("WARRANTY_DAYS", default=14)

# --- Email & notifications ---------------------------------------------------
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="KASHAD <no-reply@localhost>")
RESEND_API_KEY = env("RESEND_API_KEY", default="")
EMAIL_BACKEND = (
    "apps.core.email.ResendBackend" if RESEND_API_KEY else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_VERIFY_MAX_AGE = 60 * 60 * 48  # seconds
PASSWORD_RESET_TIMEOUT = 60 * 60 * 2
# Late projects (deadlines.scan)
AT_RISK_DAYS_LATE = env.int("AT_RISK_DAYS_LATE", default=3)
AT_RISK_DAYS_SILENT = env.int("AT_RISK_DAYS_SILENT", default=5)
# Reviewer quality (design §8.5)
REVIEWER_QUALITY_MIN = env.float("REVIEWER_QUALITY_MIN", default=70)
REVIEWER_QUALITY_RECOVER = env.float("REVIEWER_QUALITY_RECOVER", default=75)
