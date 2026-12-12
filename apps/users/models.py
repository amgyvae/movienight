from typing import Any

from django.conf import settings
from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.core.exceptions import ValidationError
from django.db.models import (
    PROTECT,
    BooleanField,
    CharField,
    CheckConstraint,
    EmailField,
    F,
    ForeignKey,
    ImageField,
    Q,
    TextField,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy

from apps.core.models import AbstractBaseModel


class UserManager(BaseUserManager):
    """Manager that creates users and superusers."""

    def create_user(
        self,
        email: str,
        username: str,
        password: str,
        **kwargs: Any,
    ) -> "User":
        """Create a regular user with a hashed password."""
        if not email:
            raise ValidationError(
                message=gettext_lazy("Email field is required."),
                code="email_empty",
            )
        if not username:
            raise ValidationError(
                message=gettext_lazy("Username field is required."),
                code="username_empty",
            )
        new_user: User = self.model(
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
            is_email_verified=True,
            **kwargs,
        )


class User(AbstractBaseUser, PermissionsMixin, AbstractBaseModel):
    """Custom user of the Movie Night app."""

    EMAIL_MAX_LENGTH = 254
    USERNAME_MAX_LENGTH = 150
    LETTERBOXD_USERNAME_MAX_LENGTH = 150
    PREFERRED_LANGUAGE_MAX_LENGTH = 2

    email = EmailField(
        max_length=EMAIL_MAX_LENGTH,
        unique=True,
        db_index=True,
        verbose_name=gettext_lazy("Email address"),
    )
    username = CharField(
        max_length=USERNAME_MAX_LENGTH,
        unique=True,
        verbose_name=gettext_lazy("Username"),
    )
    avatar = ImageField(
        upload_to="avatars/",
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Avatar"),
    )
    letterboxd_username = CharField(
        max_length=LETTERBOXD_USERNAME_MAX_LENGTH,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Letterboxd username"),
    )
    bio = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("Bio"),
    )
    is_staff = BooleanField(
        default=False,
        verbose_name=gettext_lazy("Staff status"),
    )
    is_active = BooleanField(
        default=True,
        verbose_name=gettext_lazy("Active"),
    )
    preferred_language = CharField(
        max_length=PREFERRED_LANGUAGE_MAX_LENGTH,
        choices=settings.LANGUAGES,
        default=settings.LANGUAGE_CODE,
        verbose_name=gettext_lazy("Preferred language"),
    )
    is_email_verified = BooleanField(
        default=False,
        verbose_name=gettext_lazy("Email is verified"),
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]
    objects = UserManager()

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("User")
        verbose_name_plural = gettext_lazy("Users")

    def __str__(self) -> str:
        return self.username


class Friendship(AbstractBaseModel):
    """Friend request from one user to another."""

    STATUS_MAX_LENGTH = 20
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, gettext_lazy("Pending")),
        (STATUS_ACCEPTED, gettext_lazy("Accepted")),
        (STATUS_REJECTED, gettext_lazy("Rejected")),
    )

    from_user = ForeignKey(
        to=User,
        on_delete=PROTECT,
        related_name="sent_friendships",
        verbose_name=gettext_lazy("Sender"),
    )
    to_user = ForeignKey(
        to=User,
        on_delete=PROTECT,
        related_name="received_friendships",
        verbose_name=gettext_lazy("Receiver"),
    )
    status = CharField(
        max_length=STATUS_MAX_LENGTH,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name=gettext_lazy("Status"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Friendship")
        verbose_name_plural = gettext_lazy("Friendships")
        ordering = ("-created_at",)
        constraints = [
            UniqueConstraint(
                fields=("from_user", "to_user"),
                name="unique_friendship_request",
            ),
            CheckConstraint(
                condition=~Q(from_user=F("to_user")),
                name="friendship_not_with_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.from_user} -> {self.to_user} ({self.get_status_display()})"
