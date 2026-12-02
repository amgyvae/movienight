from typing import Any

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.core.exceptions import ValidationError
from django.db.models import (
    CASCADE,
    BooleanField,
    CharField,
    EmailField,
    ForeignKey,
    ImageField,
    TextChoices,
    TextField,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy as _

from apps.core.models import AbstractBaseModel
from apps.users.constants import LANGUAGE_MAX_LENGTH


class UserManager(BaseUserManager):
    """Custom User Manager to create users and superusers."""

    def create_user(
        self,
        email: str,
        username: str,
        password: str,
        **kwargs: Any,
    ) -> "User":
        """Create a regular user."""
        if not email:
            raise ValidationError(
                message=_("Email field is required."), code="email_empty"
            )
        if not username:
            raise ValidationError(
                message=_("Username field is required."), code="username_empty"
            )

        new_user: "User" = self.model(
            email=self.normalize_email(email).lower(),
            username=username,
            **kwargs,
        )
        new_user.set_password(password)
        new_user.save(using=self._db)
        return new_user

    def create_superuser(
        self,
        email: str,
        username: str,
        password: str,
        **kwargs: Any,
    ) -> "User":
        """Create a superuser. Used by manage.py createsuperuser."""
        return self.create_user(
            email=email,
            username=username,
            password=password,
            is_staff=True,
            is_superuser=True,
            **kwargs,
        )


class User(AbstractBaseUser, PermissionsMixin, AbstractBaseModel):
    """Custom user model for the Movie Night app."""

    EMAIL_MAX_LENGTH = 254
    USERNAME_MAX_LENGTH = 150
    LETTERBOXD_USERNAME_MAX_LENGTH = 150

    class PreferredLanguage(TextChoices):
        """Languages a user can pick for the interface and emails."""

        EN = "en", _("English")
        RU = "ru", _("Russian")
        KK = "kk", _("Kazakh")

    email = EmailField(
        max_length=EMAIL_MAX_LENGTH,
        unique=True,
        db_index=True,
        verbose_name=_("Email address"),
    )
    username = CharField(
        max_length=USERNAME_MAX_LENGTH,
        unique=True,
        verbose_name=_("Username"),
    )
    avatar = ImageField(
        upload_to="avatars/",
        null=True,
        blank=True,
        verbose_name=_("Avatar"),
    )
    letterboxd_username = CharField(
        max_length=LETTERBOXD_USERNAME_MAX_LENGTH,
        blank=True,
        default="",
        verbose_name=_("Letterboxd username"),
    )
    bio = TextField(
        blank=True,
        default="",
        verbose_name=_("Bio"),
    )
    # True if the user can open the admin panel
    is_staff = BooleanField(
        default=False,
        verbose_name=_("Staff status"),
    )
    # True if the user can log in
    is_active = BooleanField(
        default=True,
        verbose_name=_("Active"),
    )
    preferred_language = CharField(
        max_length=LANGUAGE_MAX_LENGTH,
        choices=PreferredLanguage.choices,
        default=PreferredLanguage.EN,
        verbose_name=_("Preferred language"),
    )
    is_email_verified = BooleanField(
        default=False,
        verbose_name=_("Email verified"),
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]
    objects = UserManager()

    class Meta:
        """Meta data for the table."""

        verbose_name = _("User")
        verbose_name_plural = _("Users")

    def __str__(self) -> str:
        return self.username

    @property
    def has_ratings(self) -> bool:
        """Check if the user has any movie ratings."""
        return self.ratings.exists()


class Friendship(AbstractBaseModel):
    """Friendship requests between users."""

    STATUS_MAX_LENGTH = 20
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, _("Pending")),
        (STATUS_ACCEPTED, _("Accepted")),
        (STATUS_REJECTED, _("Rejected")),
    )

    from_user = ForeignKey(
        to=User,
        on_delete=CASCADE,
        related_name="sent_friendships",
        verbose_name=_("Sender"),
    )
    to_user = ForeignKey(
        to=User,
        on_delete=CASCADE,
        related_name="received_friendships",
        verbose_name=_("Receiver"),
    )
    status = CharField(
        max_length=STATUS_MAX_LENGTH,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name=_("Status"),
    )

    class Meta:
        """Meta data for the table."""

        verbose_name = _("Friendship")
        verbose_name_plural = _("Friendships")
        constraints = [
            UniqueConstraint(
                fields=("from_user", "to_user"),
                name="unique_friendship_request",
            )
        ]

    def clean(self) -> None:
        """Do not allow sending a friend request to yourself."""
        if self.from_user == self.to_user:
            raise ValidationError(
                message=_("You cannot send a friend request to yourself."),
                code="self_friendship",
            )

    def __str__(self) -> str:
        return (
            f"{self.from_user.username} -> {self.to_user.username} "
            f"({self.get_status_display()})"
        )
