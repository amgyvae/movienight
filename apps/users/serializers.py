from typing import Any

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.utils.translation import gettext_lazy
from rest_framework.serializers import (
    CharField,
    EmailField,
    ModelSerializer,
    Serializer,
    ValidationError,
)

from apps.core.filters import SearchFilterSerializer
from apps.core.mixins import WriteResponseMixin
from apps.users.caches import PreferredLanguageCacheAccessor
from apps.users.models import Friendship, User


# ----------------------------------------------
# User
#
class UserBaseSerializer(ModelSerializer):
    """Base serializer for User model."""

    class Meta:
        """Meta data of the Serializer."""

        model = User
        fields = "__all__"


class UserListSerializer(UserBaseSerializer):
    """Serializer for listing users (public data only)."""

    class Meta(UserBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "username",
            "avatar",
            "letterboxd_username",
        )


class UserDetailSerializer(UserBaseSerializer):
    """Serializer for displaying one user."""

    class Meta(UserBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "email",
            "username",
            "avatar",
            "letterboxd_username",
            "bio",
            "preferred_language",
            "is_email_verified",
            "created_at",
        )


class UserCreateSerializer(WriteResponseMixin, UserBaseSerializer):
    """Serializer for the registration of a new user."""

    password = CharField(write_only=True)

    class Meta(UserBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "email",
            "username",
            "password",
            "preferred_language",
        )

    def validate_email(self, value: str) -> str:
        """Lowercase the email and check that it is not taken yet."""
        email: str = value.lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError(gettext_lazy("This email is already taken."))
        return email

    def validate_password(self, value: str) -> str:
        """Check the password with the Django password validators."""
        validate_password(value)
        return value

    def create(self, validated_data: dict[str, Any]) -> User:
        """Create the user with a hashed password."""
        return User.objects.create_user(**validated_data)


class UserUpdateSerializer(WriteResponseMixin, UserBaseSerializer):
    """Serializer for updating the own profile."""

    response_fields = ("id", "email", "is_email_verified", "created_at", "updated_at")

    class Meta(UserBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "username",
            "avatar",
            "letterboxd_username",
            "bio",
            "preferred_language",
        )

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:
        """Save the user and delete the old language from Redis."""
        user: User = super().update(instance, validated_data)
        PreferredLanguageCacheAccessor.delete(user_id=user.id)
        return user


class UserLoginSerializer(Serializer):
    """Serializer for the login by email and password."""

    email = EmailField()
    password = CharField(write_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Find the active user with this email and password."""
        user = authenticate(
            request=self.context.get("request"),
            email=attrs["email"].lower(),
            password=attrs["password"],
        )
        if user is None:
            raise ValidationError(gettext_lazy("Invalid email or password."))
        attrs["user"] = user
        return attrs


class TokenRefreshSerializer(Serializer):
    """Serializer for the refresh token (refresh and logout)."""

    refresh = CharField()


class EmailVerificationSerializer(Serializer):
    """Serializer for the one time password from the email."""

    CODE_LENGTH = 6

    code = CharField(min_length=CODE_LENGTH, max_length=CODE_LENGTH)


# ----------------------------------------------
# Friendship
#
class FriendshipBaseSerializer(ModelSerializer):
    """Base serializer for Friendship model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Friendship
        fields = "__all__"


class FriendshipListSerializer(FriendshipBaseSerializer):
    """Serializer for listing friend requests."""

    from_user = UserListSerializer(read_only=True)
    to_user = UserListSerializer(read_only=True)

    class Meta(FriendshipBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "from_user",
            "to_user",
            "status",
            "created_at",
        )


class FriendshipCreateSerializer(WriteResponseMixin, FriendshipBaseSerializer):
    """Serializer for sending a friend request."""

    response_fields = ("id", "from_user", "status", "created_at", "updated_at")

    class Meta(FriendshipBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "to_user",
        )

    def validate_to_user(self, value: User) -> User:
        """Do not allow a request to yourself or a second request."""
        request_user: User = self.context["request"].user
        if value.id == request_user.id:
            raise ValidationError(gettext_lazy("You cannot add yourself as a friend."))
        request_exists: bool = Friendship.objects.filter(
            Q(from_user=request_user, to_user=value)
            | Q(from_user=value, to_user=request_user)
        ).exists()
        if request_exists:
            raise ValidationError(gettext_lazy("A friend request already exists."))
        return value


class FriendshipUpdateSerializer(WriteResponseMixin, FriendshipBaseSerializer):
    """Serializer for accepting or rejecting a friend request."""

    response_fields = ("id", "from_user", "to_user", "created_at", "updated_at")

    ANSWER_STATUSES = (Friendship.STATUS_ACCEPTED, Friendship.STATUS_REJECTED)

    class Meta(FriendshipBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("status",)

    def validate_status(self, value: str) -> str:
        """Allow only the answer statuses."""
        if value not in self.ANSWER_STATUSES:
            raise ValidationError(
                gettext_lazy("Status can only be accepted or rejected.")
            )
        return value


class FriendshipDetailSerializer(FriendshipListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(FriendshipListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*FriendshipListSerializer.Meta.fields, "updated_at")


class LogoutSerializer(TokenRefreshSerializer):
    """Serializer for the refresh token that must be blocked (logout)."""


# ----------------------------------------------
# Filters of the GET requests
#
class UserFilterSerializer(SearchFilterSerializer):
    """Query parameters of the users list: ?search=<username>."""
