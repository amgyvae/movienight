from django.apps import AppConfig
from django.utils.translation import gettext_lazy



class PreferencesConfig(AppConfig):
    """Configuration of the preferences app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.preferences"
    label = "preferences"
    verbose_name = gettext_lazy("Preferences")
