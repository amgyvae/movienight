from django.db.models import DateTimeField, Model
from django.utils.translation import gettext_lazy


class AbstractBaseModel(Model):
    """Abstract base model with created and updated timestamps."""

    created_at = DateTimeField(
        auto_now_add=True,
        verbose_name=gettext_lazy("Created at"),
    )
    updated_at = DateTimeField(
        auto_now=True,
        verbose_name=gettext_lazy("Updated at"),
    )

    class Meta:
        """Meta data of the abstract model."""

        abstract = True
