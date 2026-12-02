from decouple import config 

SECRET_KEY = config("MOVIENIGHT_SECRET_KEY", cast=str)
ENV_ID = config("MOVIENIGHT_ENV_ID", cast=str)

REDIS_URL: str = config("MOVIENIGHT_REDIS_URL", default="redis://localhost:6379/1")
CELERY_BROKER_URL: str = config("MOVIENIGHT_CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_EAGER: bool = config("MOVIENIGHT_CELERY_EAGER", default=False, cast=bool)
TRUST_PROXY: bool = config("MOVIENIGHT_TRUST_PROXY", default=False, cast=bool)
TMDB_API_KEY: str = config("MOVIENIGHT_TMDB_API_KEY", default="", cast=str)
DEFAULT_FROM_EMAIL: str = config("MOVIENIGHT_DEFAULT_FROM_EMAIL", default="noreply@movienight.com", cast=str)