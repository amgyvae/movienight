from django.contrib.admin import ModelAdmin, register
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy

from apps.users.models import Friendship, User


@register(User)
class CustomUserAdmin(UserAdmin):
    """User model admin configuration class."""

    list_display = (
        "id",
        "email",
        "username",
        "preferred_language",
        "is_email_verified",
        "is_active",
        "is_staff",
    )
    list_filter = (
        "preferred_language",
        "is_email_verified",
        "is_active",
        "is_staff",
    )
    search_fields = (
        "email",
        "username",
    )
    ordering = ("-created_at",)
    readonly_fields = (
        "last_login",
        "created_at",
        "updated_at",
    )
    filter_horizontal = (
        "groups",
        "user_permissions",
    )
    fieldsets = (
        (
            gettext_lazy("General information"),
            {"fields": ("email", "username", "password")},
        ),
        (
            gettext_lazy("Profile"),
            {
                "fields": (
                    "avatar",
                    "letterboxd_username",
                    "bio",
                    "preferred_language",
                    "is_email_verified",
                )
            },
        ),
        (
            gettext_lazy("Permissions"),
            {"fields": ("is_active", "is_staff", "is_superuser", "groups")},
        ),
        (
            gettext_lazy("Date and time information"),
            {"fields": ("last_login", "created_at", "updated_at")},
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "username", "password1", "password2"),
            },
        ),
    )


@register(Friendship)
class FriendshipAdmin(ModelAdmin):
    """Friendship model admin configuration class."""

    list_display = (
        "id",
        "from_user",
        "to_user",
        "status",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = (
        "from_user__username",
        "to_user__username",
    )
    list_select_related = (
        "from_user",
        "to_user",
    )
    readonly_fields = (
        "created_at",
        "updated_at",
    )
