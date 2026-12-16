from django.contrib.admin import ModelAdmin, action, display, register
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy

from apps.core.admin_utils import GRAY, GREEN, RED, colored_label, status_label
from apps.users.models import Friendship, User

INITIALS_LENGTH = 2


@register(User)
class CustomUserAdmin(UserAdmin):
    """User model admin configuration class."""

    list_display = (
        "id",
        "user_card",
        "preferred_language",
        "verified_label",
        "active_label",
        "ratings_total",
        "rooms_total",
        "is_staff",
    )
    actions = (
        "activate_users",
        "deactivate_users",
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
        "user_card",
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
            {"fields": ("user_card", "email", "username", "password")},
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

    def get_queryset(self, request: HttpRequest) -> QuerySet[User]:
        """Count ratings and rooms in the same query as the users."""
        return (
            super()
            .get_queryset(request)
            .annotate(
                ratings_total=Count("ratings", distinct=True),
                rooms_total=Count("room_memberships", distinct=True),
            )
        )

    @display(description=gettext_lazy("User"), ordering="email")
    def user_card(self, obj: User) -> SafeString:
        """Initials, username and email in one cell."""
        initials: str = (obj.username or obj.email)[:INITIALS_LENGTH].upper()
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:8px">'
            '<span style="background:#6B1D34;color:#fff;border-radius:50%;'
            "width:28px;height:28px;display:inline-flex;align-items:center;"
            'justify-content:center;font-size:12px">{}</span>'
            "<span><b>{}</b><br><small>{}</small></span></span>",
            initials,
            obj.username,
            obj.email,
        )

    @display(description=gettext_lazy("Email verified"), ordering="is_email_verified")
    def verified_label(self, obj: User) -> SafeString:
        """Green label for a verified email, gray for an unverified one."""
        if obj.is_email_verified:
            return colored_label(str(gettext_lazy("Verified")), GREEN)
        return colored_label(str(gettext_lazy("Not verified")), GRAY)

    @display(description=gettext_lazy("Active"), ordering="is_active")
    def active_label(self, obj: User) -> SafeString:
        """Green label for an active user, red for a deactivated one."""
        if obj.is_active:
            return colored_label(str(gettext_lazy("Active")), GREEN)
        return colored_label(str(gettext_lazy("Deactivated")), RED)

    @display(description=gettext_lazy("Ratings"), ordering="ratings_total")
    def ratings_total(self, obj: User) -> int:
        """Number of the ratings of the user."""
        return obj.ratings_total

    @display(description=gettext_lazy("Rooms"), ordering="rooms_total")
    def rooms_total(self, obj: User) -> int:
        """Number of the rooms where the user is a member."""
        return obj.rooms_total

    @action(description=gettext_lazy("Activate selected users"))
    def activate_users(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        """Allow the selected users to log in."""
        count: int = queryset.update(is_active=True)
        self.message_user(
            request, gettext_lazy("Users activated: %(count)s") % {"count": count}
        )

    @action(description=gettext_lazy("Deactivate selected users"))
    def deactivate_users(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        """Forbid the selected users to log in, except the current admin."""
        count: int = queryset.exclude(pk=request.user.pk).update(is_active=False)
        self.message_user(
            request, gettext_lazy("Users deactivated: %(count)s") % {"count": count}
        )


@register(Friendship)
class FriendshipAdmin(ModelAdmin):
    """Friendship model admin configuration class."""

    list_display = (
        "id",
        "from_user",
        "to_user",
        "status_label",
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

    @display(description=gettext_lazy("Status"), ordering="status")
    def status_label(self, obj: Friendship) -> SafeString:
        """Colored status of the friend request."""
        return status_label(obj.status, obj.get_status_display())
