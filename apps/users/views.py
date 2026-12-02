from rest_framework import filters, generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _

from apps.core.constants import RateLimitScope, RatePeriod
from apps.core.decorators import find_queryset_object_by_query_pk, validate_serializer_data
from apps.core.mixins import DRFResponseMixin
from apps.core.ratelimit import rate_limit
from apps.users.constants import PURPOSE_VERIFY_EMAIL
from apps.users.models import Friendship, User
from apps.users.permissions import (
    IsEmailVerified, IsFriendshipParticipant, IsFriendshipReceiver, IsOwnerOrAdmin,
)
from apps.users.serializers import (
    FriendshipSerializer, LogoutSerializer, MeSerializer, OtpCodeSerializer,
    PublicUserSerializer, RegisterSerializer,
)
from apps.users.services.friends import get_friend_ids
from apps.users.services.otp import OtpLockedError, issue_otp, verify_otp
from apps.users.services.tokens import blacklist_refresh, is_blacklisted
from apps.users.tasks import notify_friend_request, send_otp_email


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]

    @rate_limit(scope=RateLimitScope.IP, limit=5, per=RatePeriod.MINUTE)
    def post(self, request: Request, *args, **kwargs) -> Response:
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer: RegisterSerializer) -> None:
        user = serializer.save()
        issue_otp(user.pk, PURPOSE_VERIFY_EMAIL)
        transaction.on_commit(lambda: send_otp_email.delay(user.pk, PURPOSE_VERIFY_EMAIL))


class LimitedTokenObtainPairView(TokenObtainPairView):
    @rate_limit(scope=RateLimitScope.IP, limit=10, per=RatePeriod.MINUTE)
    def post(self, request: Request, *args, **kwargs) -> Response:
        return super().post(request, *args, **kwargs)


class RedisTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs: dict) -> dict:
        try:
            refresh = RefreshToken(attrs['refresh'])
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc
        if is_blacklisted(refresh['jti']):
            raise InvalidToken(_('Token is blacklisted.'))
        return super().validate(attrs)


class RedisTokenRefreshView(TokenRefreshView):
    serializer_class = RedisTokenRefreshSerializer


class LogoutView(DRFResponseMixin, APIView):
    permission_classes = [IsAuthenticated]

    @validate_serializer_data(LogoutSerializer)
    def post(self, request: Request, serializer: BaseSerializer) -> Response:
        try:
            blacklist_refresh(RefreshToken(serializer.validated_data['refresh']))
        except TokenError:
            return self.error_response(_('Invalid token.'))
        return self.no_content_response()


class RequestOtpView(DRFResponseMixin, APIView):
    permission_classes = [IsAuthenticated]

    @rate_limit(scope=RateLimitScope.USER_OR_IP, limit=3, per=RatePeriod.MINUTE)
    def post(self, request: Request) -> Response:
        issue_otp(request.user.pk, PURPOSE_VERIFY_EMAIL)
        send_otp_email.delay(request.user.pk, PURPOSE_VERIFY_EMAIL)
        return self.success_response(code=status.HTTP_202_ACCEPTED)


class VerifyEmailView(DRFResponseMixin, APIView):
    permission_classes = [IsAuthenticated]

    @rate_limit(scope=RateLimitScope.USER_OR_IP, limit=5, per=RatePeriod.MINUTE)
    @validate_serializer_data(OtpCodeSerializer)
    def post(self, request: Request, serializer: BaseSerializer) -> Response:
        code = serializer.validated_data['code']
        try:
            valid = verify_otp(request.user.pk, PURPOSE_VERIFY_EMAIL, code)
        except OtpLockedError:
            return self.error_response(
                _('Too many wrong attempts. Request a new code.'),
                code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if not valid:
            return self.error_response(_('Invalid or expired code.'))
        User.objects.filter(pk=request.user.pk).update(is_email_verified=True)
        return self.success_response({'detail': _('Email verified.')})


class MeView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = MeSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]

    def get_object(self) -> User:
        self.check_object_permissions(self.request, self.request.user)
        return self.request.user


class UserViewSet(viewsets.ModelViewSet):
    """User search (read), editing, and deletion (by the owner or an admin). Registration is handled separately."""

    queryset = User.objects.all().order_by('username')
    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    filter_backends = [filters.SearchFilter]
    search_fields = ['username']
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def get_serializer_class(self):
        return MeSerializer if self.request.user.is_staff else PublicUserSerializer


class FriendshipViewSet(DRFResponseMixin, viewsets.ModelViewSet):
    serializer_class = FriendshipSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        return Friendship.objects.filter(
            Q(from_user=user) | Q(to_user=user)
        ).select_related('from_user', 'to_user')

    def get_permissions(self):
        if self.action == 'create':
            classes = [IsAuthenticated, IsEmailVerified]
        elif self.action in ('update', 'partial_update', 'accept', 'reject'):
            classes = [IsAuthenticated, IsFriendshipReceiver]
        else:
            classes = [IsAuthenticated, IsFriendshipParticipant]
        return [cls() for cls in classes]

    @rate_limit(scope=RateLimitScope.USER, limit=10, per=RatePeriod.MINUTE)
    def create(self, request: Request, *args, **kwargs) -> Response:
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer: FriendshipSerializer) -> None:
        friendship = serializer.save(from_user=self.request.user, status=Friendship.STATUS_PENDING)
        transaction.on_commit(lambda: notify_friend_request.delay(friendship.pk))

    @action(detail=True, methods=['post'])
    @find_queryset_object_by_query_pk()
    def accept(self, request: Request, pk: str = None, obj: Friendship = None) -> Response:
        obj.status = Friendship.STATUS_ACCEPTED
        obj.save(update_fields=['status'])
        return self.success_response(self.get_serializer(obj).data)

    @action(detail=True, methods=['post'])
    @find_queryset_object_by_query_pk()
    def reject(self, request: Request, pk: str = None, obj: Friendship = None) -> Response:
        obj.status = Friendship.STATUS_REJECTED
        obj.save(update_fields=['status'])
        return self.success_response(self.get_serializer(obj).data)


class FriendsListView(generics.ListAPIView):
    serializer_class = PublicUserSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return User.objects.filter(pk__in=get_friend_ids(self.request.user.pk)).order_by('username')