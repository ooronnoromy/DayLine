"""Dayline settings. Everything that differs between computers comes from the environment."""
import sys

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from . import env

env.load_env_file()
BASE_DIR = env.BASE_DIR
TESTING = "test" in sys.argv

DEBUG = env.flag("DEBUG", False)
SECRET_KEY = env.text("SECRET_KEY")
if not SECRET_KEY:
    if not (DEBUG or TESTING or "collectstatic" in sys.argv):
        raise ImproperlyConfigured("Set SECRET_KEY. See .env.example.")
    SECRET_KEY = "development-only-key-never-use-this-in-production"

ALLOWED_HOSTS = env.items("ALLOWED_HOSTS") + (["localhost", "127.0.0.1"] if DEBUG else [])
CSRF_TRUSTED_ORIGINS = env.items("CSRF_TRUSTED_ORIGINS")
ON_RAILWAY = bool(env.text("RAILWAY_PROJECT_ID"))  # Railway sets this in every service
RAILWAY_DOMAIN = env.text("RAILWAY_PUBLIC_DOMAIN")
if ON_RAILWAY or RAILWAY_DOMAIN:
    # Railway checks the app's health from this name, also before the app has a domain.
    ALLOWED_HOSTS += ["healthcheck.railway.app"]
if RAILWAY_DOMAIN:
    ALLOWED_HOSTS += [RAILWAY_DOMAIN]
    CSRF_TRUSTED_ORIGINS += [f"https://{RAILWAY_DOMAIN}"]
SITE_URL = env.text("SITE_URL", f"https://{RAILWAY_DOMAIN}" if RAILWAY_DOMAIN
                    else "http://127.0.0.1:8000").rstrip("/")

DOMAIN_APPS = ["core", "accounts", "planner", "academics", "developer", "study", "personal",
               "finance", "wellness", "insights", "notify", "assistant"]
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages",
    "whitenoise.runserver_nostatic", "django.contrib.staticfiles", "django.contrib.humanize",
    "rest_framework", "rest_framework.authtoken",
    "allauth", "allauth.account", "allauth.mfa", "allauth.usersessions",
    "allauth.socialaccount", "allauth.socialaccount.providers.google",
    *[f"apps.{name}" for name in DOMAIN_APPS],
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "allauth.usersessions.middleware.UserSessionsMiddleware",
    "apps.core.middleware.DaylineMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {
        "context_processors": [
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
            "apps.core.context.shell",
        ],
        "builtins": ["apps.core.templatetags.dayline"],
    },
}]

# PostgreSQL in production. Without DATABASE_URL a local SQLite file is used, for trying it out.
if ON_RAILWAY and not env.text("DATABASE_URL") and "collectstatic" not in sys.argv:
    # A SQLite file inside the container would be erased by every deploy.
    raise ImproperlyConfigured("Set DATABASE_URL to ${{Postgres.DATABASE_URL}} in Railway.")
DATABASES = {"default": dj_database_url.config(
    default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60, conn_health_checks=True)}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env.text("REDIS_URL")
if REDIS_URL and not TESTING:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": REDIS_URL}}

# ---------- accounts ----------
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend",
                           "allauth.account.auth_backends.AuthenticationBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"} for name in (
        "UserAttributeSimilarityValidator", "MinimumLengthValidator",
        "CommonPasswordValidator", "NumericPasswordValidator")]
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "dashboard"
ACCOUNT_ADAPTER = "apps.accounts.adapter.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "apps.accounts.adapter.SocialAdapter"
ACCOUNT_FORMS = {"login": "apps.accounts.forms.LoginForm",
                 "signup": "apps.accounts.forms.SignupForm"}
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
EMAIL_CONFIGURED = bool(env.text("EMAIL_HOST"))
# Without an email server nobody could receive the link, so it can only be required with one.
ACCOUNT_EMAIL_VERIFICATION = "mandatory" if EMAIL_CONFIGURED else "optional"
ACCOUNT_LOGIN_BY_CODE_ENABLED = EMAIL_CONFIGURED  # one-time code by email
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_RATE_LIMITS = {"login_failed": "10/m/ip,5/5m/key"}
ALLAUTH_TRUSTED_PROXY_COUNT = int(env.text("TRUSTED_PROXY_COUNT", "1" if ON_RAILWAY else "0"))
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Dayline"
MFA_ALLOW_UNVERIFIED_EMAIL = not EMAIL_CONFIGURED
USERSESSIONS_TRACK_ACTIVITY = True
GOOGLE_LOGIN = bool(env.text("GOOGLE_CLIENT_ID") and env.text("GOOGLE_CLIENT_SECRET"))
SOCIALACCOUNT_PROVIDERS = {"google": {
    "APPS": [{"client_id": env.text("GOOGLE_CLIENT_ID"),
              "secret": env.text("GOOGLE_CLIENT_SECRET")}] if GOOGLE_LOGIN else [],
    "SCOPE": ["profile", "email"], "AUTH_PARAMS": {"access_type": "online"}}}
ALLOW_REGISTRATION = env.flag("ALLOW_REGISTRATION", True)
TURNSTILE_SITE_KEY = env.text("TURNSTILE_SITE_KEY")
TURNSTILE_SECRET_KEY = env.text("TURNSTILE_SECRET_KEY")

# ---------- email ----------
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_CONFIGURED
                 else "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env.text("EMAIL_HOST")
EMAIL_PORT = int(env.text("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env.text("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env.text("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env.flag("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env.text("DEFAULT_FROM_EMAIL", "Dayline <dayline@localhost>")

# ---------- language and time ----------
LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

# ---------- files ----------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_ROOT = env.text("MEDIA_ROOT", str(BASE_DIR / "media"))  # served only through a checked view
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
                    if DEBUG or TESTING
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
MAX_UPLOAD_MB = 10
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# ---------- API ----------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": "600/min"},
}

# ---------- background work ----------
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TASK_IGNORE_RESULT = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "reminders": {"task": "apps.notify.tasks.send_reminders", "schedule": 60.0},
    "clean-bin": {"task": "apps.notify.tasks.empty_old_bin", "schedule": 86400.0},
}

# ---------- optional services ----------
AI_BASE_URL = env.text("AI_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
AI_API_KEY = env.text("AI_API_KEY")
AI_MODEL = env.text("AI_MODEL")
VAPID_PRIVATE_KEY = env.text("VAPID_PRIVATE_KEY")
VAPID_CONTACT = env.contact(env.text("VAPID_CONTACT", SITE_URL))

# ---------- security ----------
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
if not DEBUG and not TESTING and env.flag("HTTPS", True):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"

LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"dayline": {"level": "INFO"}},
}
if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    ACCOUNT_RATE_LIMITS = False
