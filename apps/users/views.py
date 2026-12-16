from typing import Any

from django.db.models import Q, QuerySet
from django.utils.translation import gettext, gettext_lazy
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
)
from rest_framework.viewsets import ViewSet
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.decorators import (
    find_queryset_object_by_query_pk,
    validate_serializer_data,
)
from apps.core.mixins import DRFResponseMixin
from apps.core.paginators import CustomPageNumberPagination
from apps.core.queue import QueueUnavailable, enqueue, enqueue_after_commit
from apps.core.ratelimit import (
    PERIOD_MINUTE,
    SCOPE_IP,
    SCOPE_USER,
    rate_limit,
)
from apps.users.caches import (
    OneTimePasswordCacheAccessor,
    TokenBlacklistCacheAccessor,
)
from apps.users.models import Friendship, User
from apps.users.permissions import (
    IsEmailVerified,
    IsFriendshipParticipant,
    IsFriendshipReceiver,
    IsUserOwnerOrAdmin,
)
from apps.users.serializers import (
    EmailVerificationSerializer,
    FriendshipCreateSerializer,
    FriendshipDetailSerializer,
    FriendshipListSerializer,
    FriendshipUpdateSerializer,
    LogoutSerializer,
    TokenRefreshSerializer,
    UserCreateSerializer,
    UserDetailSerializer,
    UserFilterSerializer,
    UserListSerializer,
    UserLoginSerializer,
    UserUpdateSerializer,
)
from apps.users.tasks import send_friend_request_email, send_verification_email

ACCESS_TOKEN_HEADER = "X-Access-Token"
REFRESH_TOKEN_HEADER = "X-Refresh-Token"


class UserViewSet(DRFResponseMixin, ViewSet):
    """Users: registration, login, profile and email verification."""

    queryset = User.objects.filter(is_active=True)
    permission_classes = (IsUserOwnerOrAdmin,)

    @validate_serializer_data(serializer_class=UserFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return active users page by page. ?search= filters by username."""
        users: QuerySet[User] = self.queryset.order_by("username")
        search: str = kwargs["validated_data"].get("search", "")
        if search:
            users = users.filter(username__icontains=search)
        return self.get_drf_response(
            request=request,
            data=users,
            serializer_class=UserListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("User")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one user. Private fields only for the owner or staff."""
        user: User = kwargs["object"]
        is_owner_or_staff: bool = user.id == request.user.id or request.user.is_staff
        return self.get_drf_response(
            request=request,
            data=user,
            serializer_class=(
                UserDetailSerializer if is_owner_or_staff else UserListSerializer
            ),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("User")
    )
    @validate_serializer_data(serializer_class=UserUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Update the profile of the user."""
        self.check_object_permissions(request, kwargs["object"])
        user: User = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=user,
            serializer_class=UserUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("User")
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Deactivate the account (the data of the user stays in the database)."""
        user: User = kwargs["object"]
        self.check_object_permissions(request, user)
        user.is_active = False
        user.save(update_fields=("is_active", "updated_at"))
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(
        methods=("POST",),
        detail=False,
        url_path="register",
        url_name="register",
        permission_classes=(AllowAny,),
    )
    @rate_limit(scope=SCOPE_IP, limit=5, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=UserCreateSerializer)
    def register(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a user and send the email verification code."""
        user: User = kwargs["serializer"].save()
        OneTimePasswordCacheAccessor.create(user.id)
        enqueue_after_commit(send_verification_email, user.id)
        return self.get_drf_response(
            request=request,
            data=user,
            serializer_class=UserCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="login",
        url_name="login",
        permission_classes=(AllowAny,),
    )
    @rate_limit(scope=SCOPE_IP, limit=10, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=UserLoginSerializer)
    def login(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the access and refresh tokens."""
        user: User = kwargs["validated_data"]["user"]
        refresh_token: RefreshToken = RefreshToken.for_user(user)
        return DRFResponse(
            data={
                "id": user.id,
                "email": user.email,
                "access": str(refresh_token.access_token),
                "refresh": str(refresh_token),
            },
            status=HTTP_200_OK,
            headers={
                ACCESS_TOKEN_HEADER: str(refresh_token.access_token),
                REFRESH_TOKEN_HEADER: str(refresh_token),
            },
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="token/refresh",
        url_name="token-refresh",
        permission_classes=(AllowAny,),
    )
    @validate_serializer_data(serializer_class=TokenRefreshSerializer)
    def token_refresh(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Return a new access token if the refresh token is not blocked."""
        try:
            refresh_token = RefreshToken(kwargs["validated_data"]["refresh"])
        except TokenError:
            return DRFResponse(
                data={"detail": gettext("Token is invalid or expired.")},
                status=HTTP_401_UNAUTHORIZED,
            )
        if TokenBlacklistCacheAccessor.contains(refresh_token["jti"]):
            return DRFResponse(
                data={"detail": gettext("Token is blocked. Log in again.")},
                status=HTTP_401_UNAUTHORIZED,
            )
        return DRFResponse(
            data={"access": str(refresh_token.access_token)},
            status=HTTP_200_OK,
            headers={ACCESS_TOKEN_HEADER: str(refresh_token.access_token)},
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="logout",
        url_name="logout",
    )
    @validate_serializer_data(serializer_class=LogoutSerializer)
    def logout(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Block the refresh token in Redis until it expires."""
        try:
            refresh_token = RefreshToken(kwargs["validated_data"]["refresh"])
        except TokenError:
            return DRFResponse(
                data={"detail": gettext("Token is invalid or expired.")},
                status=HTTP_400_BAD_REQUEST,
            )
        TokenBlacklistCacheAccessor.add(
            jti=refresh_token["jti"],
            expires_at=refresh_token["exp"],
        )
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(
        methods=("GET",),
        detail=False,
        url_path="me",
        url_name="me",
    )
    def me(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the profile of the current user."""
        return self.get_drf_response(
            request=request,
            data=request.user,
            serializer_class=UserDetailSerializer,
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="verify-email/send",
        url_name="verify-email-send",
    )
    @rate_limit(scope=SCOPE_USER, limit=3, period=PERIOD_MINUTE)
    def send_verification_code(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Create a new code and send it by email."""
        OneTimePasswordCacheAccessor.create(request.user.id)
        try:
            enqueue(send_verification_email, request.user.id)
        except QueueUnavailable:
            OneTimePasswordCacheAccessor.delete(request.user.id)
            raise
        return DRFResponse(
            data={"detail": gettext("The code has been sent to your email.")},
            status=HTTP_200_OK,
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="verify-email",
        url_name="verify-email",
    )
    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=EmailVerificationSerializer)
    def verify_email(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Check the code from the email and mark the email as verified."""
        code: str = kwargs["validated_data"]["code"]
        if not OneTimePasswordCacheAccessor.check(request.user.id, code):
            return DRFResponse(
                data={"detail": gettext("The code is wrong or expired.")},
                status=HTTP_400_BAD_REQUEST,
            )
        request.user.is_email_verified = True
        request.user.save(update_fields=("is_email_verified", "updated_at"))
        return DRFResponse(
            data={"detail": gettext("Your email is verified.")},
            status=HTTP_200_OK,
        )

    @action(
        methods=("GET",),
        detail=False,
        url_path="friends",
        url_name="friends",
    )
    def friends(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the friends of the current user."""
        friendships: QuerySet[Friendship] = Friendship.objects.filter(
            Q(from_user=request.user) | Q(to_user=request.user),
            status=Friendship.STATUS_ACCEPTED,
        )
        friend_ids: set[int] = set()
        for from_user_id, to_user_id in friendships.values_list(
            "from_user_id", "to_user_id"
        ):
            friend_ids.add(
                to_user_id if from_user_id == request.user.id else from_user_id
            )
        return self.get_drf_response(
            request=request,
            data=self.queryset.filter(id__in=friend_ids).order_by("username"),
            serializer_class=UserListSerializer,
            many=True,
        )


class FriendshipViewSet(DRFResponseMixin, ViewSet):
    """Friend requests: send, answer, list and delete."""

    queryset = Friendship.objects.select_related("from_user", "to_user")
    permission_classes = (IsFriendshipParticipant,)

    def get_permissions(self) -> list[BasePermission]:
        """Use other permissions for sending and answering requests."""
        if self.action == "create":
            return [IsEmailVerified()]
        if self.action == "partial_update":
            return [IsFriendshipReceiver()]
        return super().get_permissions()

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the friend requests of the current user."""
        friendships: QuerySet[Friendship] = self.queryset.filter(
            Q(from_user=request.user) | Q(to_user=request.user)
        ).order_by("-created_at")
        return self.get_drf_response(
            request=request,
            data=friendships,
            serializer_class=FriendshipListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Friendship")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one friend request of the current user."""
        friendship: Friendship = kwargs["object"]
        self.check_object_permissions(request, friendship)
        return self.get_drf_response(
            request=request,
            data=friendship,
            serializer_class=FriendshipDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=10, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=FriendshipCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Send a friend request and notify the receiver by email."""
        friendship: Friendship = kwargs["serializer"].save(from_user=request.user)
        enqueue_after_commit(send_friend_request_email, friendship.id)
        return self.get_drf_response(
            request=request,
            data=friendship,
            serializer_class=FriendshipCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Friendship")
    )
    @validate_serializer_data(serializer_class=FriendshipUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Accept or reject a friend request."""
        self.check_object_permissions(request, kwargs["object"])
        friendship: Friendship = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=friendship,
            serializer_class=FriendshipUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Friendship")
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a friend request or remove a friend."""
        friendship: Friendship = kwargs["object"]
        self.check_object_permissions(request, friendship)
        friendship.delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)
