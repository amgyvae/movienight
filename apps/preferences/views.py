from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count
from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from apps.core.constants import RateLimitScope, RatePeriod
from apps.core.paginators import CustomPageNumberPagination
from apps.core.ratelimit import rate_limit
from apps.preferences.caches import (
    CACHE_TTL,
    acquire_import_lock,
    profile_key,
    progress_key,
    publish_progress,
    release_import_lock,
)
from apps.preferences.models import ImportJob, TasteProfile, UserRating, WatchlistItem
from apps.preferences.permissions import (
    ImportJobEditable,
    IsAdminOrSystemWrite,
    IsOwner,
)
from apps.preferences.serializers import (
    ImportJobSerializer,
    TasteProfileSerializer,
    UnmatchedEntrySerializer,
    UserRatingSerializer,
    WatchlistItemSerializer,
)
from apps.preferences.tasks import (
    ACTIVE_STATUSES,
    process_import_job,
    recalculate_taste_profile,
)


class ImportConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = _("Another import is already running.")


class QueueUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = _("The task queue is unavailable. Try again later.")


class OwnerQuerysetMixin:
    permission_classes = (IsOwner,)
    pagination_class = CustomPageNumberPagination

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user).order_by("-pk")


class RatingViewSet(OwnerQuerysetMixin, viewsets.ModelViewSet):
    queryset = UserRating.objects.select_related("movie")
    serializer_class = UserRatingSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")

    def perform_create(self, serializer):
        self.save_rating(serializer)

    def perform_update(self, serializer):
        self.save_rating(serializer)

    def save_rating(self, serializer):
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
            serializer.validate(serializer.validated_data)
            serializer.save(user=self.request.user)
            cache.delete(profile_key(self.request.user.pk))
            transaction.on_commit(
                lambda: recalculate_taste_profile.delay(self.request.user.pk),
                robust=True,
            )

    def perform_destroy(self, instance):
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
            instance.delete()
            cache.delete(profile_key(self.request.user.pk))
            transaction.on_commit(
                lambda: recalculate_taste_profile.delay(self.request.user.pk),
                robust=True,
            )

    @rate_limit(scope=RateLimitScope.USER, limit=30, per=RatePeriod.MINUTE)
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @rate_limit(scope=RateLimitScope.USER, limit=30, per=RatePeriod.MINUTE)
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    @action(detail=False, methods=("get",))
    def stats(self, request):
        data = self.get_queryset().aggregate(
            count=Count("id"), average=Avg("normalized_rating")
        )
        data["watchlist_count"] = WatchlistItem.objects.filter(
            user=request.user
        ).count()
        data["imports_count"] = ImportJob.objects.filter(user=request.user).count()
        return Response(data)


class WatchlistViewSet(OwnerQuerysetMixin, viewsets.ModelViewSet):
    queryset = WatchlistItem.objects.select_related("movie")
    serializer_class = WatchlistItemSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")

    def perform_create(self, serializer):
        self.save_watchlist(serializer)

    def perform_update(self, serializer):
        self.save_watchlist(serializer)

    def save_watchlist(self, serializer):
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
            serializer.validate(serializer.validated_data)
            serializer.save(user=self.request.user)

    @rate_limit(scope=RateLimitScope.USER, limit=30, per=RatePeriod.MINUTE)
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)


class ImportJobViewSet(
    OwnerQuerysetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = ImportJob.objects.all()
    serializer_class = ImportJobSerializer
    permission_classes = (ImportJobEditable,)

    @rate_limit(scope=RateLimitScope.USER, limit=3, per=RatePeriod.MINUTE)
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = acquire_import_lock(request.user.pk)
        if not token:
            raise ImportConflict
        try:
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if ImportJob.objects.filter(
                    user=request.user, status__in=ACTIVE_STATUSES
                ).exists():
                    raise ImportConflict
                job = serializer.save(user=request.user)
            self.enqueue(job, token)
        except Exception:
            release_import_lock(request.user.pk, token)
            raise
        return Response(self.get_serializer(job).data, status=status.HTTP_201_CREATED)

    def enqueue(self, job, token):
        try:
            publish_progress(job)
            process_import_job.delay(job.pk, lock_token=token)
        except Exception as exc:
            ImportJob.objects.filter(pk=job.pk, status=ImportJob.STATUS_PENDING).update(
                status=ImportJob.STATUS_FAILED,
            )
            job.refresh_from_db()
            publish_progress(job)
            raise QueueUnavailable from exc

    @action(detail=True, methods=("get",))
    @rate_limit(scope=RateLimitScope.USER, limit=60, per=RatePeriod.MINUTE)
    def progress(self, request, pk=None):
        job = self.get_object()
        data = cache.get(progress_key(job.pk))
        expected = {
            "status": job.status,
            "total": job.total,
            "matched": job.matched,
            "failed": job.failed,
        }
        if data is None or any(
            data.get(key) != value for key, value in expected.items()
        ):
            data = publish_progress(job)
        return Response(data)

    @action(detail=True, methods=("post",))
    @rate_limit(scope=RateLimitScope.USER, limit=3, per=RatePeriod.MINUTE)
    def retry(self, request, pk=None):
        job = self.get_object()
        token = acquire_import_lock(request.user.pk)
        if not token:
            raise ImportConflict
        try:
            with transaction.atomic():
                job = ImportJob.objects.select_for_update().get(pk=job.pk)
                self.check_object_permissions(request, job)
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if ImportJob.objects.filter(
                    user=request.user, status__in=ACTIVE_STATUSES
                ).exists():
                    raise ImportConflict
                job.status = ImportJob.STATUS_PENDING
                job.total = job.matched = job.failed = 0
                job.save()
            self.enqueue(job, token)
        except Exception:
            release_import_lock(request.user.pk, token)
            raise
        return Response(self.get_serializer(job).data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=("post",))
    @rate_limit(scope=RateLimitScope.USER, limit=10, per=RatePeriod.MINUTE)
    def cancel(self, request, pk=None):
        job = self.get_object()
        with transaction.atomic():
            job = ImportJob.objects.select_for_update().get(pk=job.pk)
            self.check_object_permissions(request, job)
            job.status = ImportJob.STATUS_CANCELLED
            job.save()
        # The worker releases its own lease after observing cancellation.
        publish_progress(job)
        return Response(self.get_serializer(job).data)

    @action(detail=True, methods=("get",))
    def unmatched(self, request, pk=None):
        job = self.get_object()
        entries = job.unmatched_entries.filter(resolved_movie__isnull=True).order_by(
            "pk"
        )
        page = self.paginate_queryset(entries)
        return self.get_paginated_response(
            UnmatchedEntrySerializer(page, many=True).data
        )


class TasteProfileViewSet(OwnerQuerysetMixin, viewsets.ModelViewSet):
    queryset = TasteProfile.objects.all()
    serializer_class = TasteProfileSerializer
    permission_classes = (IsOwner, IsAdminOrSystemWrite)
    http_method_names = ("get", "post", "patch", "delete", "head", "options")

    def get_permissions(self):
        if self.action == "recalculate":
            return [IsOwner()]
        return super().get_permissions()

    def list(self, request, *args, **kwargs):
        key = profile_key(request.user.pk)
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            data = cache.get(key)
            if data is None:
                data = self.get_serializer(self.get_queryset(), many=True).data
                cache.set(key, data, timeout=CACHE_TTL)
        return Response(data)

    def perform_create(self, serializer):
        self.save_profile(serializer)

    def perform_update(self, serializer):
        self.save_profile(serializer)

    def save_profile(self, serializer):
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
            serializer.save(user=self.request.user)
            cache.delete(profile_key(self.request.user.pk))

    def perform_destroy(self, instance):
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
            instance.delete()
            cache.delete(profile_key(self.request.user.pk))

    @action(detail=False, methods=("post",))
    @rate_limit(scope=RateLimitScope.USER, limit=2, per=RatePeriod.MINUTE)
    def recalculate(self, request):
        try:
            recalculate_taste_profile.delay(request.user.pk)
        except Exception as exc:
            raise QueueUnavailable from exc
        return Response(
            {"detail": _("Taste profile recalculation queued.")},
            status=status.HTTP_202_ACCEPTED,
        )
