from django.contrib.admin import ModelAdmin, TabularInline, register
from django.utils.translation import gettext_lazy

from apps.rooms.models import Room, RoomMember


class RoomMemberInline(TabularInline):
    """Members shown inside the room page."""

    model = RoomMember
    extra = 0
    fields = (
        "user",
        "is_ready",
        "created_at",
    )
    readonly_fields = ("created_at",)


@register(Room)
class RoomAdmin(ModelAdmin):
    """Room model admin configuration class."""

    list_display = (
        "id",
        "name",
        "code",
        "status",
        "owner",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = (
        "name",
        "code",
        "owner__username",
    )
    list_select_related = ("owner",)
    readonly_fields = (
        "code",
        "created_at",
        "updated_at",
    )
    inlines = (RoomMemberInline,)
    fieldsets = (
        (
            gettext_lazy("General information"),
            {"fields": ("name", "owner", "code", "status")},
        ),
        (
            gettext_lazy("Date and time information"),
            {"fields": ("created_at", "updated_at")},
        ),
    )


@register(RoomMember)
class RoomMemberAdmin(ModelAdmin):
    """RoomMember model admin configuration class."""

    list_display = (
        "id",
        "room",
        "user",
        "is_ready",
        "created_at",
    )
    list_filter = ("is_ready",)
    search_fields = (
        "room__name",
        "user__username",
    )
    list_select_related = (
        "room",
        "user",
    )
