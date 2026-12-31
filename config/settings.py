"""One settings file. DEBUG=1 is for your own machine; without it the strict values apply."""

import atexit
import shutil
import sys
import tempfile
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

from config import env, project

BASE_DIR = Path(__file__).resolve().parent.parent
env.load(Path(env.text("HEAVEN_ENV", str(BASE_DIR / ".env"))))

DEBUG = env.flag("DEBUG")
TESTING = "test" in sys.argv[1:2]
LIVE = not DEBUG and not TESTING

SECRET_KEY = (
    env.required("SECRET_KEY", "a long random text. `openssl rand -hex 32` prints one.")
    if LIVE
    else "only-for-development-and-tests"
)
ALLOWED_HOSTS = env.names("ALLOWED_HOSTS") if LIVE else ["localhost", "127.0.0.1", "testserver"]
if LIVE:
    env.required("ALLOWED_HOSTS", "the name this app answers to, such as heaven.home.arpa.")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.forms",
    "core",
    "accounts",
    *project.APPS,
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    *(["whitenoise.middleware.WhiteNoiseMiddleware"] if LIVE else []),
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Refuses every page that does not say who may see it.
    "core.access.AccessMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            # In every template without a `load` line: naturaltime, intcomma and the like.
            "builtins": ["django.contrib.humanize.templatetags.humanize"],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context.shell",
            ],
        },
    },
]
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

# Everything the family keeps: the database, the files, and what is still being uploaded. One
# folder, so that all of it is on the disk you choose and one backup covers it.
DATA_DIR = Path(
    env.required("DATA_DIR", "the folder on your persistent disk, such as /srv/heaven-data.")
    if LIVE
    else env.text("DATA_DIR", str(BASE_DIR / "data"))
)
if TESTING:
    DATA_DIR = Path(tempfile.mkdtemp(prefix="heaven-test-"))
    atexit.register(shutil.rmtree, DATA_DIR, ignore_errors=True)
DATA_READY = DATA_DIR / ".heaven-data"
# Commands that work before the folder is ready, or without it.
if LIVE and not DATA_READY.exists() and sys.argv[1:2] not in (["prepare_data"], ["restore"]):
    # Otherwise a disk that is not mounted looks like an empty Heaven, and fills the wrong disk.
    raise ImproperlyConfigured(
        f"{DATA_DIR} is not a Heaven data folder. Is the disk mounted? For a new one, run "
        "`manage.py prepare_data` once."
    )

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "heaven.sqlite3",
        "OPTIONS": {
            # Writers wait for each other instead of failing.
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;",
        },
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}", "OPTIONS": options}
    for name, options in [
        ("UserAttributeSimilarityValidator", {"user_attributes": ("name", "email")}),
        ("MinimumLengthValidator", {"min_length": 12}),
        ("CommonPasswordValidator", {}),
        ("NumericPasswordValidator", {}),
    ]
]
LOGIN_URL = "accounts:sign-in"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "accounts:sign-in"
PASSWORD_RESET_TIMEOUT = 24 * 60 * 60
# Signed out after 30 days without a visit. core.access keeps it going once a day: saving on every
# request would write to the database for each piece of an upload.
SESSION_COOKIE_AGE = 30 * 24 * 60 * 60
CSRF_COOKIE_HTTPONLY = True

LANGUAGE_CODE = "en-us"
USE_I18N = False
USE_TZ = True
TIME_ZONE = env.text("TIME_ZONE", "America/New_York")

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if LIVE
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

# The largest file somebody may upload, and the space uploads always leave free on the disk.
MAX_FILE_BYTES = int(env.text("MAX_FILE_MB", "20480")) * 1024 * 1024
MIN_FREE_BYTES = int(env.text("MIN_FREE_MB", "5120")) * 1024 * 1024
# Files are sent in pieces of this size. deploy/Caddyfile* must let a little more through.
CHUNK_BYTES = 8 * 1024 * 1024
# Days until something in Trash is deleted for good. 0 keeps it until somebody restores it.
TRASH_DAYS = int(env.text("TRASH_DAYS", "30"))
# An upload that nobody continues is thrown away after this long.
UPLOAD_HOURS = 24

# The proxy adds the visitor's real address as the last X-Forwarded-For entry. Leave this off
# when nothing is in front of the app, or visitors could make addresses up.
BEHIND_PROXY = env.flag("BEHIND_PROXY")

X_FRAME_OPTIONS = "DENY"
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
}
if DEBUG and not TESTING:
    # Django's own error page has inline styles, and you will want to read it.
    SECURE_CSP = {}
if LIVE:
    CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if BEHIND_PROXY else None
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 365 * 24 * 60 * 60
    # Only this name. Its other subdomains, and the browsers' preload list, are not ours to promise.
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    # Without this Django logs a crash nowhere once DEBUG is off.
    "loggers": {"django": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    LOGGING["loggers"]["django"]["level"] = "CRITICAL"
