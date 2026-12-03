"""Base settings. Environment-specific overrides live in dev.py / prod.py."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.accounts",
    "apps.organization",
    "apps.resources",
    "apps.bookings",
    "apps.approvals",
    "apps.audit",
    "apps.notifications",
    "apps.reports",
    "apps.branding",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "conf.urls"
WSGI_APPLICATION = "conf.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.notifications.context_processors.unread",
                "apps.branding.context_processors.brand",
            ],
        },
    },
]

# PostgreSQL is required in production: booking overlap protection relies on
# a PostgreSQL exclusion constraint. SQLite is allowed for local development.
DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'irbs_dev.sqlite3'}")}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    # Serialise writers: with deferred transactions two requests could both pass the
    # availability check before either writes. (PostgreSQL has its exclusion constraint.)
    DATABASES["default"].setdefault("OPTIONS", {})["transaction_mode"] = "IMMEDIATE"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{n}"}
    for n in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

# Sessions and security headers
SESSION_COOKIE_AGE = env.int("SESSION_COOKIE_AGE", default=8 * 3600)  # seconds (8 h working day)
SESSION_COOKIE_SAMESITE = "Lax"
CSP_REPORT_ONLY = env.bool("CSP_REPORT_ONLY", default=False)  # True to trial a stricter policy
# Login throttling (apps.accounts.throttle). TRUST_X_FORWARDED_FOR only behind your own proxy.
LOGIN_MAX_FAILURES = env.int("LOGIN_MAX_FAILURES", default=5)  # per username
LOGIN_MAX_FAILURES_PER_IP = env.int("LOGIN_MAX_FAILURES_PER_IP", default=30)
LOGIN_LOCKOUT_MINUTES = env.int("LOGIN_LOCKOUT_MINUTES", default=15)
RESET_MAX_REQUESTS_PER_IP = env.int("RESET_MAX_REQUESTS_PER_IP", default=10)  # password-reset requests/hour
TRUST_X_FORWARDED_FOR = env.bool("TRUST_X_FORWARDED_FOR", default=False)

LANGUAGE_CODE = "en-us"
# URL prefix of the Django admin portal (no slashes). Change it in .env to hide it from scanners.
ADMIN_URL = env("ADMIN_URL", default="admin").strip("/") or "admin"
TIME_ZONE = env("TIME_ZONE", default="Asia/Kolkata")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = env.path("STATIC_ROOT", default=str(BASE_DIR / "staticfiles"))
MEDIA_URL = "media/"
MEDIA_ROOT = env.path("MEDIA_ROOT", default=str(BASE_DIR / "media"))  # uploaded images; back this up

EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=25)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
# Email copies of notifications: off unless SMTP is configured and this is switched on.
NOTIFICATION_EMAIL = env.bool("NOTIFICATION_EMAIL", default=False)
SITE_URL = env("SITE_URL", default="http://localhost:8000")  # used for links inside emails
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="irbs@localhost")

# Operating hours seeded for a newly created resource (Mon–Fri). Editable per resource.
DEFAULT_OPENING_HOURS = ("09:00", "17:00")
DEFAULT_OPENING_WEEKDAYS = (0, 1, 2, 3, 4)
MAX_IMAGE_UPLOAD_BYTES = 2 * 1024 * 1024
