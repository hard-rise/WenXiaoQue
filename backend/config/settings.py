import os
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from .model_config import model_config

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env", override=False)


def env_bool(name, default=False):
    return os.getenv(name, str(default)).lower() in ("true", "1", "yes")


DEBUG = env_bool("DEBUG")
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
CSRF_TRUSTED_ORIGINS = [
    x for x in os.getenv("CSRF_TRUSTED_ORIGINS", PUBLIC_BASE_URL).split(",") if x
]
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "accounts",
    "core",
]
MIDDLEWARE = [
    "core.membership.private_api",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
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
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.getenv("DB_NAME", "wenxiaoque"),
        "USER": os.getenv("DB_USER", "wenxiaoque"),
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            "connect_timeout": 5,
        },
        "TEST": {"NAME": os.getenv("TEST_DB_NAME", "wenxiaoquetest")},
    }
}


def check_database_names(database, test_database):
    if not test_database.strip() or test_database.strip().casefold() == database.strip().casefold():
        raise ImproperlyConfigured("Set TEST_DB_NAME to a separate, nonempty test database")


check_database_names(DATABASES["default"]["NAME"], DATABASES["default"]["TEST"]["NAME"])
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "wqx_cache"}
}
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "runtime" / "static"
RUNTIME_ROOT = Path(os.getenv("RUNTIME_ROOT", str(BASE_DIR / "runtime")))
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.filebased.EmailBackend")
EMAIL_FILE_PATH = RUNTIME_ROOT / "mail"
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL")
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@wenxiaoque.local")
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", not DEBUG)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 31536000 if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
X_FRAME_OPTIONS = "DENY"
REST_FRAMEWORK = {
    "NUM_PROXIES": 1 if not DEBUG else 0,
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/hour",
        "user": "1200/hour",
        "auth": "10/hour",
        "login": os.getenv("LOGIN_THROTTLE_RATE", "10/minute"),
    },
    "EXCEPTION_HANDLER": "core.api_errors.exception_handler",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "闻小鹊 API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
}
AI_ENABLED = env_bool("AI_ENABLED")
_ai = model_config(os.environ)
AI_PROVIDER = _ai["provider"]
AI_MODEL = _ai["model"]
AI_BASE_URL = _ai["base_url"]
AI_API_KEY = _ai["api_key"]
AI_INPUT_PRICE = _ai["input_price"]
AI_OUTPUT_PRICE = _ai["output_price"]
AI_THINKING = _ai["thinking"]
AI_REASONING_EFFORT = _ai["effort"]
AI_TIMEOUT_SECONDS = _ai["timeout"]
# A zero monthly/daily cap disables that legacy restriction; weekly money remains bounded.
AI_WEEK_BUDGET = Decimal(os.getenv("AI_WEEK_BUDGET_CNY", "20"))
_month_budget = Decimal(os.getenv("AI_MONTH_BUDGET_CNY", "0"))
AI_MONTH_BUDGET = _month_budget if _month_budget > 0 else None
AI_DAILY_REQUESTS = int(os.getenv("AI_DAILY_REQUESTS", "0"))
AI_DAILY_ARTICLES = int(os.getenv("AI_DAILY_ARTICLES", "0"))
AI_SOURCE_MAX_CHARS = int(os.getenv("AI_SOURCE_MAX_CHARS", "16000"))
if not AI_WEEK_BUDGET.is_finite() or AI_WEEK_BUDGET <= 0:
    raise ImproperlyConfigured("AI_WEEK_BUDGET_CNY must be positive")
if AI_DAILY_REQUESTS < 0 or AI_DAILY_ARTICLES < 0 or not 6000 <= AI_SOURCE_MAX_CHARS <= 24000:
    raise ImproperlyConfigured("Invalid AI candidate or source limits")
SOURCE_HTTP_TRANSPORT = os.getenv("SOURCE_HTTP_TRANSPORT", "httpx")
SOURCE_STANDARD_HTTP_HOSTS = {
    host.strip().lower()
    for host in os.getenv("SOURCE_STANDARD_HTTP_HOSTS", "").split(",")
    if host.strip()
}
if SOURCE_HTTP_TRANSPORT not in {"httpx", "urllib"}:
    raise ImproperlyConfigured("SOURCE_HTTP_TRANSPORT must be httpx or urllib")
AI_MAX_OUTPUT_TOKENS = _ai["max_tokens"]
SCHEDULER_ENABLED = env_bool("SCHEDULER_ENABLED")
COLLECT_HOURS = [int(x) for x in os.getenv("COLLECT_HOURS", "9,18").split(",")]
ANALYZE_HOUR = int(os.getenv("ANALYZE_HOUR", "20"))
WEEKLY_HOUR = int(os.getenv("WEEKLY_HOUR", "9"))
DEV_FAKE_IP_HOSTS = {
    h.strip().lower() for h in os.getenv("DEV_FAKE_IP_HOSTS", "").split(",") if h.strip()
}
if DEV_FAKE_IP_HOSTS and not DEBUG:
    raise ImproperlyConfigured("DEV_FAKE_IP_HOSTS is only allowed in local DEBUG mode")
if not DEBUG and (SECRET_KEY.startswith(("dev-", "replace-")) or len(SECRET_KEY) < 50):
    raise ImproperlyConfigured("Production requires a strong independent DJANGO_SECRET_KEY")


# Shared database limits survive application restarts. No CAPTCHA bypass in production.
AUTH_GUARD_LIMITS = {
    "captcha_minute": int(os.getenv("CAPTCHA_PER_MINUTE", "30")),
    "email_ip_minute": int(os.getenv("AUTH_EMAIL_IP_PER_MINUTE", "6")),
    "email_ip_hour": int(os.getenv("AUTH_EMAIL_IP_PER_HOUR", "30")),
    "mail_cooldown": int(os.getenv("AUTH_MAIL_COOLDOWN_SECONDS", "60")),
    "mail_per_hour": int(os.getenv("AUTH_MAIL_PER_HOUR", "5")),
    "mail_per_day": int(os.getenv("AUTH_MAIL_PER_DAY", "10")),
    "login_minute": int(os.getenv("AUTH_LOGIN_PER_MINUTE", "10")),
}
