import os
from datetime import timedelta

from settings.conf import *  # noqa  (даёт SECRET_KEY, ENV_ID, REDIS_URL, CELERY_BROKER_URL, ...)

from apps.movies.schedule import BEAT_SCHEDULE as MOVIES_BEAT
from apps.preferences.schedule import BEAT_SCHEDULE as PREFERENCES_BEAT
from apps.rooms.schedule import BEAT_SCHEDULE as ROOMS_BEAT
from apps.users.schedule import BEAT_SCHEDULE as USERS_BEAT
from apps.voting.schedule import BEAT_SCHEDULE as VOTING_BEAT

# path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_URLCONF = 'settings.urls'
WSGI_APPLICATION = 'settings.wsgi.application'
ASGI_APPLICATION = 'settings.asgi.application'

# apps
DJANGO_AND_THIRD_PARTY_APPS = [
    'modeltranslation',     
    'jazzmin',            
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',                   
]

PROJECT_APPS = [
    "apps.users.apps.UsersConfig",
    "apps.core.apps.CoreConfig",
    "apps.movies.apps.MoviesConfig",
    "apps.preferences.apps.PreferencesConfig",
    "apps.rooms.apps.RoomsConfig",
    "apps.voting.apps.VotingConfig",
    "apps.web.apps.WebConfig",
]

INSTALLED_APPS = DJANGO_AND_THIRD_PARTY_APPS + PROJECT_APPS

AUTH_USER_MODEL = 'users.User'

# Middleware | Templates | Validators
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.core.middleware.LanguageMiddleware',      
]

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Redis / cache (переменные приходят из settings/conf.py)
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    }
}

# NEW: DRF и JWT
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PAGINATION_CLASS': 'apps.core.paginators.DefaultPagination',
    'PAGE_SIZE': 20,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'USER_ID_CLAIM': 'user_id',         
}

# Internationalization
LANGUAGE_CODE = 'en'                    
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True
LANGUAGES = [
    ('en', 'English'),
    ('ru', 'Русский'),
    ('kk', 'Қазақша'),
]
MODELTRANSLATION_DEFAULT_LANGUAGE = 'en'
MODELTRANSLATION_LANGUAGES = ('en', 'ru', 'kk')
MODELTRANSLATION_FALLBACK_LANGUAGES = {
    'default': ('en',),
}

# Celery
CELERY_BROKER_URL = CELERY_BROKER_URL           
CELERY_RESULT_BACKEND = CELERY_BROKER_URL       
CELERY_TASK_ALWAYS_EAGER = CELERY_EAGER
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_BEAT_SCHEDULE = {
    **USERS_BEAT, **MOVIES_BEAT, **PREFERENCES_BEAT, **ROOMS_BEAT, **VOTING_BEAT,
}                      

# Email
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'   

# Static / media
STATIC_URL = '/static/'
MEDIA_URL = '/media/'                            
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

from settings.jazzmin_conf import *  # noqa: E402,F401,F403