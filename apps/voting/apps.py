from django.apps import AppConfig
from django.utils.translation import gettext_lazy


class VotingConfig(AppConfig):
    """Configuration of the voting app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.voting"
    label = "voting"
    verbose_name = gettext_lazy("Voting")
