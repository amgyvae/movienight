from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class UsersConfig(AppConfig):
    """Configuration of the users app."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.users'
    label = 'users'
    verbose_name = _('Users')

    def ready(self) -> None:
        """Connect signal handlers when Django starts."""
        from apps.users import signals  # noqa: F401
