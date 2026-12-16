from typing import Any

from django.db import transaction
from django.db.models import Count, Prefetch, Q, QuerySet
from django.utils.translation import gettext
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_202_ACCEPTED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
)
from rest_framework.viewsets import ViewSet

from apps.core.decorators import (
    find_queryset_object_by_query_pk,
    validate_serializer_data,
)
from apps.core.mixins import DRFResponseMixin
from apps.core.paginators import CustomPageNumberPagination
from apps.core.queue import enqueue_after_commit
from apps.core.ratelimit import (
    PERIOD_MINUTE,
    SCOPE_USER,
    SCOPE_USER_OR_IP,
    rate_limit,
)
from apps.preferences.models import UserRating
from apps.rooms.caches import JoinAttemptsCacheAccessor, RoomCardCacheAccessor
from apps.rooms.models import Room, RoomMember, generate_room_code
from apps.rooms.permissions import (
    CanJoinRoom,
    IsOwnMembership,
    IsRoomMember,
    IsRoomOpen,
    IsRoomOwner,
)
from apps.rooms.serializers import (
    RoomCreateSerializer,
    RoomDetailSerializer,
    RoomInviteSerializer,
    RoomJoinResultSerializer,
    RoomJoinSerializer,
    RoomListSerializer,
    RoomMemberCreateSerializer,
    RoomMemberDetailSerializer,
    RoomMemberFilterSerializer,
    RoomMemberListSerializer,
    RoomMemberUpdateSerializer,
    RoomUpdateSerializer,
)
from apps.rooms.tasks import notify_voting_started, send_room_invites
from apps.users.models import Friendship
from apps.voting.models import VotingSession

MIN_MEMBERS_TO_START = 2


class RoomViewSet(DRFResponseMixin, ViewSet):
    """Rooms: create, join by code, start the voting."""

    OWNER_ACTIONS = ("partial_update", "destroy", "start")
    OPEN_ROOM_OWNER_ACTIONS = ("invite", "regenerate_code")

    queryset = Room.objects.select_related("owner").prefetch_related(
        Prefetch("members", queryset=RoomMember.objects.select_related("user"))
    )
    permission_classes = (IsRoomMember,)

    def get_permissions(self) -> list[BasePermission]:
        """Only the owner manages the room, only ready users join rooms."""
        if self.action in self.OWNER_ACTIONS:
            return [IsRoomOwner()]
        if self.action in self.OPEN_ROOM_OWNER_ACTIONS:
            return [IsRoomOwner(), IsRoomOpen()]
        if self.action == "join":
            return [CanJoinRoom()]
        return super().get_permissions()

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the rooms of the current user."""
        rooms: QuerySet[Room] = (
            self.queryset.filter(
                id__in=RoomMember.objects.filter(user=request.user).values("room_id")
            )
            .annotate(members_count=Count("members"))
            .order_by("-created_at")
        )
        return self.get_drf_response(
            request=request,
            data=rooms,
            serializer_class=RoomListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the room card from Redis or from the database."""
        room: Room = kwargs["object"]
        self.check_object_permissions(request, room)
        data: dict[str, Any] | None = RoomCardCacheAccessor.get(room.id)
        if data is None:
            data = RoomDetailSerializer(room).data
            RoomCardCacheAccessor.set(room.id, data)
        return DRFResponse(data=data)

    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=RoomCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a room. The owner becomes its first member."""
        with transaction.atomic():
            room: Room = kwargs["serializer"].save(owner=request.user)
            RoomMember.objects.create(room=room, user=request.user, is_ready=True)
        return self.get_drf_response(
            request=request,
            data=room,
            serializer_class=RoomCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    @validate_serializer_data(serializer_class=RoomUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Rename the room."""
        self.check_object_permissions(request, kwargs["object"])
        room: Room = kwargs["serializer"].save()
        RoomCardCacheAccessor.delete(room.id)
        return self.get_drf_response(
            request=request,
            data=room,
            serializer_class=RoomUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a room that is not voting now."""
        room: Room = kwargs["object"]
        self.check_object_permissions(request, room)
        if room.status == Room.STATUS_VOTING:
            return DRFResponse(
                data={"detail": gettext("The room is voting now.")},
                status=HTTP_400_BAD_REQUEST,
            )
        room_id: int = room.id
        room.delete()
        RoomCardCacheAccessor.delete(room_id)
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(
        methods=("POST",),
        detail=False,
        url_path="join",
        url_name="join",
    )
    @rate_limit(scope=SCOPE_USER_OR_IP, limit=5, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=RoomJoinSerializer)
    def join(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Join a room by its code. Wrong codes are counted in Redis."""
        if JoinAttemptsCacheAccessor.is_blocked(request.user.id):
            return DRFResponse(
                data={"detail": gettext("Too many wrong codes. Try again later.")},
                status=HTTP_429_TOO_MANY_REQUESTS,
            )
        room: Room | None = Room.objects.filter(
            code=kwargs["validated_data"]["code"]
        ).first()
        if room is None:
            JoinAttemptsCacheAccessor.add_fail(request.user.id)
            return DRFResponse(
                data={"detail": gettext("Room not found.")},
                status=HTTP_404_NOT_FOUND,
            )
        if room.status != Room.STATUS_OPEN:
            return DRFResponse(
                data={"detail": gettext("The room is not open.")},
                status=HTTP_400_BAD_REQUEST,
            )
        RoomMember.objects.get_or_create(room=room, user=request.user)
        JoinAttemptsCacheAccessor.reset(request.user.id)
        RoomCardCacheAccessor.delete(room.id)
        return self.get_drf_response(
            request=request,
            data=room,
            serializer_class=RoomJoinResultSerializer,
        )

    @action(
        methods=("POST",),
        detail=True,
        url_path="start",
        url_name="start",
    )
    @rate_limit(scope=SCOPE_USER, limit=2, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    def start(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Start the voting: candidates are chosen by Celery."""
        room: Room = kwargs["object"]
        self.check_object_permissions(request, room)
        member_ids: set[int] = set(room.members.values_list("user_id", flat=True))
        error: str | None = None
        if room.status != Room.STATUS_OPEN:
            error = gettext("The room is not open.")
        elif len(member_ids) < MIN_MEMBERS_TO_START:
            error = gettext("At least two members are needed to start.")
        else:
            rated_ids: set[int] = set(
                UserRating.objects.filter(user_id__in=member_ids).values_list(
                    "user_id", flat=True
                )
            )
            if rated_ids != member_ids:
                error = gettext("Every member must have movie ratings.")
        if error:
            return DRFResponse(data={"detail": error}, status=HTTP_400_BAD_REQUEST)

        try:
            VotingSession.start(room=room)
        except ValueError as error:
            return DRFResponse(
                data={"detail": str(error)},
                status=HTTP_400_BAD_REQUEST,
            )
        RoomCardCacheAccessor.delete(room.id)
        enqueue_after_commit(notify_voting_started, room.id)
        return DRFResponse(
            data={"detail": gettext("Voting has started.")},
            status=HTTP_202_ACCEPTED,
        )

    @action(
        methods=("POST",),
        detail=True,
        url_path="regenerate-code",
        url_name="regenerate-code",
    )
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    def regenerate_code(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Give the room a new code, for example when the old one was leaked."""
        room: Room = kwargs["object"]
        self.check_object_permissions(request, room)
        new_code: str = generate_room_code()
        while Room.objects.filter(code=new_code).exists():
            new_code = generate_room_code()
        room.code = new_code
        room.save(update_fields=("code", "updated_at"))
        RoomCardCacheAccessor.delete(room.id)
        return DRFResponse(data={"code": room.code}, status=HTTP_200_OK)

    @action(
        methods=("POST",),
        detail=True,
        url_path="invite",
        url_name="invite",
    )
    @rate_limit(scope=SCOPE_USER, limit=10, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Room")
    @validate_serializer_data(serializer_class=RoomInviteSerializer)
    def invite(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Send the room code to friends by email. Not friends are skipped."""
        room: Room = kwargs["object"]
        self.check_object_permissions(request, room)
        friendships = Friendship.objects.filter(
            Q(from_user=request.user) | Q(to_user=request.user),
            status=Friendship.STATUS_ACCEPTED,
        ).values_list("from_user_id", "to_user_id")
        friend_ids: set[int] = {
            to_id if from_id == request.user.id else from_id
            for from_id, to_id in friendships
        }
        user_ids: list[int] = [
            user_id
            for user_id in kwargs["validated_data"]["friend_ids"]
            if user_id in friend_ids
        ]
        enqueue_after_commit(send_room_invites, room.id, user_ids)
        return DRFResponse(data={"invited": len(user_ids)}, status=HTTP_202_ACCEPTED)


class RoomMemberViewSet(DRFResponseMixin, ViewSet):
    """Members of rooms: add a friend, set ready, leave."""

    queryset = RoomMember.objects.select_related("room", "user")
    permission_classes = (IsOwnMembership,)

    def get_permissions(self) -> list[BasePermission]:
        """Read: members of the room. Ready flag: only me. Delete: me or the owner."""
        if self.action in ("list", "retrieve"):
            return [IsRoomMember()]
        if self.action == "partial_update":
            return [IsOwnMembership(), IsRoomOpen()]
        if self.action == "destroy":
            return [(IsOwnMembership | IsRoomOwner)()]
        return super().get_permissions()

    @validate_serializer_data(serializer_class=RoomMemberFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the members of my rooms. ?room= filters by room."""
        members: QuerySet[RoomMember] = self.queryset.filter(
            room__members__user=request.user
        ).order_by("room_id", "created_at")
        if "room" in kwargs["validated_data"]:
            members = members.filter(room_id=kwargs["validated_data"]["room"])
        return self.get_drf_response(
            request=request,
            data=members,
            serializer_class=RoomMemberListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Member")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one membership of a room where I am a member."""
        member: RoomMember = kwargs["object"]
        self.check_object_permissions(request, member.room)
        return self.get_drf_response(
            request=request,
            data=member,
            serializer_class=RoomMemberDetailSerializer,
        )

    @validate_serializer_data(serializer_class=RoomMemberCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """The owner adds a friend to the room."""
        member: RoomMember = kwargs["serializer"].save()
        RoomCardCacheAccessor.delete(member.room_id)
        return self.get_drf_response(
            request=request,
            data=member,
            serializer_class=RoomMemberCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Member")
    @validate_serializer_data(serializer_class=RoomMemberUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Set or unset the ready flag of my membership."""
        member: RoomMember = kwargs["object"]
        self.check_object_permissions(request, member)
        member = kwargs["serializer"].save()
        RoomCardCacheAccessor.delete(member.room_id)
        return self.get_drf_response(
            request=request,
            data=member,
            serializer_class=RoomMemberUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Member")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Leave the room, or the owner removes a member."""
        member: RoomMember = kwargs["object"]
        self.check_object_permissions(request, member)
        room: Room = member.room
        if room.status == Room.STATUS_VOTING:
            return DRFResponse(
                data={"detail": gettext("You cannot leave during the voting.")},
                status=HTTP_400_BAD_REQUEST,
            )
        if member.user_id == room.owner_id:
            return DRFResponse(
                data={"detail": gettext("The owner cannot leave. Delete the room.")},
                status=HTTP_400_BAD_REQUEST,
            )
        member.delete()
        RoomCardCacheAccessor.delete(room.id)
        return DRFResponse(status=HTTP_204_NO_CONTENT)
