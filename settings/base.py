import os

from django.utils.translation import gettext_lazy

from apps.movies.schedule import BEAT_SCHEDULE as MOVIES_BEAT_SCHEDULE
from apps.preferences.schedule import BEAT_SCHEDULE as PREFERENCES_BEAT_SCHEDULE
from apps.rooms.schedule import BEAT_SCHEDULE as ROOMS_BEAT_SCHEDULE
from apps.users.schedule import BEAT_SCHEDULE as USERS_BEAT_SCHEDULE
from apps.voting.schedule import BEAT_SCHEDULE as VOTING_BEAT_SCHEDULE
from settings.conf import *  # noqa: F403

# ----------------------------------------------
# Path
#
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_URLCONF = "settings.urls"
WSGI_APPLICATION = "settings.wsgi.application"
ASGI_APPLICATION = "settings.asgi.application"

# ----------------------------------------------
# Apps
#
DJANGO_AND_THIRD_PARTY_APPS = [
    "jazzmin",
    "apps.core.admin_config.DashboardAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
]
PROJECT_APPS = [
    "apps.core.apps.CoreConfig",
    "apps.users.apps.UsersConfig",
    "apps.movies.apps.MoviesConfig",
    "apps.preferences.apps.PreferencesConfig",
    "apps.rooms.apps.RoomsConfig",
    "apps.voting.apps.VotingConfig",
    "apps.web.apps.WebConfig",
]
INSTALLED_APPS = DJANGO_AND_THIRD_PARTY_APPS + PROJECT_APPS

AUTH_USER_MODEL = "users.User"

# ----------------------------------------------
# Middleware | Templates | Validators
#
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "apps.users.middlewares.UserLanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation."
        "UserAttributeSimilarityValidator",
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ----------------------------------------------
# Redis cache
#
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,  # noqa: F405
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    }
}

# ----------------------------------------------
# Internationalization
#
ENGLISH_LANGUAGE_CODE = "en"
RUSSIAN_LANGUAGE_CODE = "ru"
KAZAKH_LANGUAGE_CODE = "kk"
LANGUAGES = (
    (ENGLISH_LANGUAGE_CODE, gettext_lazy("English")),
    (RUSSIAN_LANGUAGE_CODE, gettext_lazy("Russian")),
    (KAZAKH_LANGUAGE_CODE, gettext_lazy("Kazakh")),
)
LANGUAGE_CODE = ENGLISH_LANGUAGE_CODE
USE_I18N = True
LOCALE_PATHS = [
    os.path.join(BASE_DIR, "locale"),
]
TIME_ZONE = "UTC"
USE_TZ = True

# ----------------------------------------------
# Celery
#
CELERY_BROKER_URL = REDIS_URL  # noqa: F405
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    **USERS_BEAT_SCHEDULE,
    **MOVIES_BEAT_SCHEDULE,
    **PREFERENCES_BEAT_SCHEDULE,
    **ROOMS_BEAT_SCHEDULE,
    **VOTING_BEAT_SCHEDULE,
}

# ----------------------------------------------
# Static | Media
#
STATIC_URL = "static/"
MEDIA_URL = "media/"
MEDIA_ROOT = os.path.join(BASE_DIR, "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ----------------------------------------------
# Admin theme (Jazzmin)
#
from settings.jazzmin_conf import *  # noqa: E402, F403
