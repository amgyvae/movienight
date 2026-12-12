from decouple import config

from settings.base import *  # noqa

DEBUG = False

ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql_psycopg2",
        "NAME": config("MOVIENIGHT_POSTGRES_DB", cast=str),
        "USER": config("MOVIENIGHT_POSTGRES_USER", cast=str),
        "PASSWORD": config("MOVIENIGHT_POSTGRES_PASSWORD", cast=str),
        "HOST": config("MOVIENIGHT_POSTGRES_HOST", cast=str),
        "PORT": config("MOVIENIGHT_POSTGRES_PORT", cast=str),
    }
}
