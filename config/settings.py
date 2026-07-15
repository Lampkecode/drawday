"""DrawDay Django settings.

All deploy-varying values come from the environment (.env in local dev).
Database: Postgres in docker-compose/CI/production via DATABASE_URL;
falls back to SQLite for zero-dependency local dev on a machine without
Docker/Postgres. Postgres-only features (RLS hardening, procrastinate
queue) are introduced in later phases behind the same DATABASE_URL switch.
"""

import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)
environ.Env.read_env(BASE_DIR / ".env")

# Windows dev: point WeasyPrint at project-local Pango DLLs (see
# scripts/fetch_gtk_dlls.py). No-op everywhere else.
_gtk_bin = BASE_DIR / ".gtk" / "bin"
if _gtk_bin.is_dir():
    os.environ.setdefault("WEASYPRINT_DLL_DIRECTORIES", str(_gtk_bin))

SECRET_KEY = env("SECRET_KEY", default="dev-only-insecure-key-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "allauth",
    "allauth.account",
    "hijack",
    "hijack.contrib.admin",
    # DrawDay apps
    "core",
    "accounts",
    "lenders",
    "jobs",
    "subs",
    "draws",
    "documents",
    "comms",
    "ops",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "hijack.middleware.HijackUserMiddleware",
    "accounts.tenancy.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
DATABASES["default"]["CONN_MAX_AGE"] = 60

AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

# allauth: email-only login; public signup is CLOSED — DrawDay accounts are
# provisioned by the internal admin during onboarding (see accounts.adapter).
ACCOUNT_ADAPTER = "accounts.adapter.NoSignupAccountAdapter"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"  # accounts are admin-provisioned; addresses are known-good
ACCOUNT_LOGIN_BY_CODE_ENABLED = True  # "magic link"-style email code login (spec: acceptable)
ACCOUNT_SESSION_REMEMBER = True
LOGIN_REDIRECT_URL = "home"
LOGIN_URL = "account_login"
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"  # store UTC; render in the account's timezone (default America/New_York)
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Documents live in PRIVATE storage: S3-compatible when configured (MinIO in
# compose, real S3 in prod), local filesystem otherwise. Files are only ever
# served through authenticated, tenant-checked views — never a public URL.
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = ""  # deliberately unrouted; downloads go through documents.views
S3_ENDPOINT_URL = env("S3_ENDPOINT_URL", default="")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
if S3_ENDPOINT_URL:
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "endpoint_url": S3_ENDPOINT_URL,
            "access_key": env("S3_ACCESS_KEY_ID", default=""),
            "secret_key": env("S3_SECRET_ACCESS_KEY", default=""),
            "bucket_name": env("S3_BUCKET", default="drawday-documents"),
            "default_acl": "private",
            "querystring_expire": 300,  # presigned URLs are short-lived
        },
    }
if DEBUG:
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

# Background jobs: eager (inline) by default so a no-Postgres dev machine
# runs the full product; flip to false where Postgres + a procrastinate
# worker exist (compose/prod). See core/tasks.py.
TASKS_EAGER = env.bool("TASKS_EAGER", default=True)
if not TASKS_EAGER:
    # Postgres-backed queue; tables come from procrastinate's own migrations.
    INSTALLED_APPS.append("procrastinate.contrib.django")

# SMS (F4): console/DB fake by default — full chase/sign/photo flow works
# with no Twilio account. Set SMS_TRANSPORT=twilio + creds for real sends.
SMS_TRANSPORT = env("SMS_TRANSPORT", default="console")
TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN", default="")
DEFAULT_SMS_FROM = env("DEFAULT_SMS_FROM", default="+15550100000")
# Absolute base for links sent by SMS (sub-facing sign pages).
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", default="http://localhost:8000")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="drawday@localhost")

# Impersonation (internal support): staff-only, audited via accounts signals.
HIJACK_PERMISSION_CHECK = "hijack.permissions.superusers_and_staff"

# Security hardening applied when not in debug (i.e., anything deployed).
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_REFERRER_POLICY = "same-origin"

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

SENTRY_DSN = env("SENTRY_DSN", default="")
if SENTRY_DSN:  # observability hook — wired fully in Phase 6
    import sentry_sdk

    sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.1)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        # WeasyPrint narrates all 7 render steps at INFO — noise per PDF.
        "weasyprint": {"level": "WARNING"},
        "fontTools": {"level": "WARNING"},
    },
}
