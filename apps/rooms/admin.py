from django.contrib.admin import ModelAdmin, TabularInline, action, display, register
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy

from apps.core.admin_utils import status_label
from apps.rooms.caches import RoomCardCacheAccessor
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
        "status_label",
        "owner",
        "members_count",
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
    actions = ("close_rooms",)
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

    def get_queryset(self, request: HttpRequest) -> QuerySet[Room]:
        """Count the members in the same query as the rooms."""
        return super().get_queryset(request).annotate(members_total=Count("members"))

    @display(description=gettext_lazy("Members"), ordering="members_total")
    def members_count(self, obj: Room) -> int:
        """Number of members of the room."""
        return obj.members_total

    @display(description=gettext_lazy("Status"), ordering="status")
    def status_label(self, obj: Room) -> SafeString:
        """Colored status of the room."""
        return status_label(obj.status, obj.get_status_display())

    @action(description=gettext_lazy("Close selected rooms"))
    def close_rooms(self, request: HttpRequest, queryset: QuerySet[Room]) -> None:
        """Set the finished status and forget the cached cards."""
        room_ids: list[int] = list(queryset.values_list("id", flat=True))
        Room.objects.filter(id__in=room_ids).update(status=Room.STATUS_FINISHED)
        for room_id in room_ids:
            RoomCardCacheAccessor.delete(room_id)
        self.message_user(
            request, gettext_lazy("Rooms closed: %(count)s") % {"count": len(room_ids)}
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
