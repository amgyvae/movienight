from django.apps import AppConfig
from django.utils.translation import gettext_lazy


class RoomsConfig(AppConfig):
    """Configuration of the rooms app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.rooms"
    label = "rooms"
    verbose_name = gettext_lazy("Rooms")
