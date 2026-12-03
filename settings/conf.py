from datetime import timedelta

from decouple import config

# ----------------------------------------------
# Environment variables
#
SECRET_KEY: str = config("MOVIENIGHT_SECRET_KEY", cast=str)
ENV_ID: str = config("MOVIENIGHT_ENV_ID", cast=str)

# ----------------------------------------------
# Redis
#
REDIS_URL: str = config(
    "MOVIENIGHT_REDIS_URL",
    default="redis://localhost:6379/0",
    cast=str,
)

# ----------------------------------------------
# TMDB
#
TMDB_API_KEY: str = config("MOVIENIGHT_TMDB_API_KEY", default="", cast=str)

# ----------------------------------------------
# Email
#
DEFAULT_FROM_EMAIL: str = config(
    "MOVIENIGHT_DEFAULT_FROM_EMAIL",
    default="noreply@movienight.local",
    cast=str,
)

# ----------------------------------------------
# Django REST Framework
#
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
}

# ----------------------------------------------
# Simple JWT
#
ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 1

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=ACCESS_TOKEN_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=REFRESH_TOKEN_DAYS),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}
