from django.apps import AppConfig
from django.utils.translation import gettext_lazy


class MoviesConfig(AppConfig):
    """Configuration of the movies app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.movies"
    label = "movies"
    verbose_name = gettext_lazy("Movies")
