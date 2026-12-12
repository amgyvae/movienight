from typing import Any

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, QuerySet
from django.utils.translation import gettext_lazy
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import BaseSerializer
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_202_ACCEPTED,
    HTTP_204_NO_CONTENT,
)
from rest_framework.viewsets import ViewSet

from apps.core.decorators import (
    find_queryset_object_by_query_pk,
    validate_serializer_data,
)
from apps.core.mixins import DRFResponseMixin
from apps.core.paginators import CustomPageNumberPagination
from apps.core.ratelimit import (
    PERIOD_MINUTE,
    SCOPE_USER,
    rate_limit,
)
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
    ImportJobCreateSerializer,
    ImportJobDetailSerializer,
    ImportJobFilterSerializer,
    ImportJobListSerializer,
    ImportJobStatusSerializer,
    TasteProfileCreateSerializer,
    TasteProfileDetailSerializer,
    TasteProfileFilterSerializer,
    TasteProfileListSerializer,
    TasteProfileUpdateSerializer,
    UnmatchedEntrySerializer,
    UserRatingCreateSerializer,
    UserRatingDetailSerializer,
    UserRatingFilterSerializer,
    UserRatingListSerializer,
    UserRatingUpdateSerializer,
    WatchlistItemCreateSerializer,
    WatchlistItemDetailSerializer,
    WatchlistItemFilterSerializer,
    WatchlistItemListSerializer,
    WatchlistItemUpdateSerializer,
)
from apps.preferences.tasks import (
    ACTIVE_STATUSES,
    process_import_job,
    recalculate_taste_profile,
)

WRITE_RATE_LIMIT = 30
IMPORT_CREATE_RATE_LIMIT = 3
IMPORT_RETRY_RATE_LIMIT = 3
IMPORT_CANCEL_RATE_LIMIT = 10
PROGRESS_RATE_LIMIT = 60
RECALCULATE_RATE_LIMIT = 2


class ImportConflict(APIException):
    """Raised when the user already has an active import."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = gettext_lazy("Another import is already running.")


class QueueUnavailable(APIException):
    """Raised when Celery cannot accept the task."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = gettext_lazy("The task queue is unavailable. Try again later.")


class UserLockMixin:
    """Serialize the writes of one user with a row lock on the user."""

    def lock_user(self, user_id: int) -> None:
        """Lock the user row until the end of the current transaction."""
        get_user_model().objects.select_for_update().get(pk=user_id)


class OwnerListMixin(DRFResponseMixin, UserLockMixin):
    """Shared parts of the views that show only the objects of the user."""

    def get_owner_queryset(self, request: DRFRequest) -> QuerySet:
        """Return the objects of the current user, newest first."""
        return self.queryset.filter(user=request.user).order_by("-pk")

    def paginated_list(
        self,
        request: DRFRequest,
        data: QuerySet,
        serializer_class: type[BaseSerializer],
    ) -> DRFResponse:
        """Answer with one page of the objects."""
        return self.get_drf_response(
            request=request,
            data=data,
            serializer_class=serializer_class,
            many=True,
            paginator=CustomPageNumberPagination(),
        )


class RatingViewSet(OwnerListMixin, ViewSet):
    """Movie ratings of the current user."""

    permission_classes = (IsOwner,)
    queryset = UserRating.objects.select_related("movie")
    entity_name = gettext_lazy("Rating")

    def filter_ratings(
        self, request: DRFRequest, filters: dict[str, Any]
    ) -> QuerySet[UserRating]:
        """Filters: ?source=letterboxd|manual, ?movie=<id>."""
        ratings: QuerySet[UserRating] = self.get_owner_queryset(request)
        if "source" in filters:
            ratings = ratings.filter(source=filters["source"])
        if "movie" in filters:
            ratings = ratings.filter(movie_id=filters["movie"])
        return ratings

    @validate_serializer_data(serializer_class=UserRatingFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the ratings page by page."""
        return self.paginated_list(
            request,
            self.filter_ratings(request, kwargs["validated_data"]),
            UserRatingListSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one rating."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=UserRatingDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=WRITE_RATE_LIMIT, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=UserRatingCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a rating."""
        rating: UserRating = self.save_rating(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=rating,
            serializer_class=UserRatingCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @rate_limit(scope=SCOPE_USER, limit=WRITE_RATE_LIMIT, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    @validate_serializer_data(serializer_class=UserRatingUpdateSerializer)
    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """Change a rating."""
        rating: UserRating = self.save_rating(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=rating,
            serializer_class=UserRatingUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a rating and rebuild the taste profile."""
        with transaction.atomic():
            self.lock_user(request.user.pk)
            kwargs["object"].delete()
            self.refresh_profile(request.user.pk)
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    def save_rating(
        self, request: DRFRequest, serializer: BaseSerializer
    ) -> UserRating:
        """Validate once more under the lock, save and rebuild the profile."""
        with transaction.atomic():
            self.lock_user(request.user.pk)
            serializer.validate(serializer.validated_data)
            rating: UserRating = serializer.save(user=request.user)
            self.refresh_profile(request.user.pk)
        return rating

    @staticmethod
    def refresh_profile(user_id: int) -> None:
        """Drop the cached profile and ask Celery to recalculate it."""
        cache.delete(profile_key(user_id))
        transaction.on_commit(
            lambda: recalculate_taste_profile.delay(user_id),
            robust=True,
        )

    @action(detail=False, methods=("GET",), url_path="stats", url_name="stats")
    def stats(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the count and the average of the ratings of the user."""
        data: dict[str, Any] = self.get_owner_queryset(request).aggregate(
            count=Count("id"), average=Avg("normalized_rating")
        )
        data["watchlist_count"] = WatchlistItem.objects.filter(
            user=request.user
        ).count()
        data["imports_count"] = ImportJob.objects.filter(user=request.user).count()
        return DRFResponse(data, status=HTTP_200_OK)


class WatchlistViewSet(OwnerListMixin, ViewSet):
    """Watchlist of the current user."""

    permission_classes = (IsOwner,)
    queryset = WatchlistItem.objects.select_related("movie")
    entity_name = gettext_lazy("Watchlist item")

    def filter_items(
        self, request: DRFRequest, filters: dict[str, Any]
    ) -> QuerySet[WatchlistItem]:
        """Filters: ?is_watched=true|false, ?movie=<id>."""
        items: QuerySet[WatchlistItem] = self.get_owner_queryset(request)
        if filters.get("is_watched") is not None:
            items = items.filter(is_watched=filters["is_watched"])
        if "movie" in filters:
            items = items.filter(movie_id=filters["movie"])
        return items

    @validate_serializer_data(serializer_class=WatchlistItemFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the watchlist page by page."""
        return self.paginated_list(
            request,
            self.filter_items(request, kwargs["validated_data"]),
            WatchlistItemListSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one watchlist item."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=WatchlistItemDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=WRITE_RATE_LIMIT, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=WatchlistItemCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Add a movie to the watchlist."""
        item: WatchlistItem = self.save_item(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=item,
            serializer_class=WatchlistItemCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    @validate_serializer_data(serializer_class=WatchlistItemUpdateSerializer)
    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """Mark an item as watched or not watched."""
        item: WatchlistItem = self.save_item(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=item,
            serializer_class=WatchlistItemUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Remove a movie from the watchlist."""
        kwargs["object"].delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    def save_item(
        self, request: DRFRequest, serializer: BaseSerializer
    ) -> WatchlistItem:
        """Validate once more under the lock and save."""
        with transaction.atomic():
            self.lock_user(request.user.pk)
            serializer.validate(serializer.validated_data)
            return serializer.save(user=request.user)


class ImportJobViewSet(OwnerListMixin, ViewSet):
    """Upload a CSV file, follow the import progress, retry or cancel it."""

    permission_classes = (ImportJobEditable,)
    queryset = ImportJob.objects.all()
    entity_name = gettext_lazy("Import")

    def filter_jobs(
        self, request: DRFRequest, filters: dict[str, Any]
    ) -> QuerySet[ImportJob]:
        """Filter: ?status=pending|processing|completed|failed|cancelled."""
        jobs: QuerySet[ImportJob] = self.get_owner_queryset(request)
        if "status" in filters:
            jobs = jobs.filter(status=filters["status"])
        return jobs

    @validate_serializer_data(serializer_class=ImportJobFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the imports page by page."""
        return self.paginated_list(
            request,
            self.filter_jobs(request, kwargs["validated_data"]),
            ImportJobListSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one import."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=ImportJobDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=IMPORT_CREATE_RATE_LIMIT, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=ImportJobCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Save the file and start the import in Celery."""
        token: str | None = acquire_import_lock(request.user.pk)
        if not token:
            raise ImportConflict
        try:
            with transaction.atomic():
                self.lock_user(request.user.pk)
                self.ensure_no_active_import(request.user.pk)
                job: ImportJob = kwargs["serializer"].save(user=request.user)
            self.enqueue(job, token)
        except Exception:
            release_import_lock(request.user.pk, token)
            raise
        return self.get_drf_response(
            request=request,
            data=job,
            serializer_class=ImportJobCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @staticmethod
    def ensure_no_active_import(user_id: int) -> None:
        """Raise ImportConflict when the user has a running import."""
        if ImportJob.objects.filter(
            user_id=user_id, status__in=ACTIVE_STATUSES
        ).exists():
            raise ImportConflict

    @staticmethod
    def enqueue(job: ImportJob, token: str) -> None:
        """Send the job to Celery or mark it as failed."""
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

    @action(
        detail=True,
        methods=("GET",),
        url_path="progress",
        url_name="progress",
    )
    @rate_limit(scope=SCOPE_USER, limit=PROGRESS_RATE_LIMIT, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def progress(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the progress from Redis, rebuilding it when it is stale."""
        job: ImportJob = kwargs["object"]
        data: dict[str, Any] | None = cache.get(progress_key(job.pk))
        expected: dict[str, Any] = {
            "status": job.status,
            "total": job.total,
            "matched": job.matched,
            "failed": job.failed,
        }
        if data is None or any(
            data.get(key) != value for key, value in expected.items()
        ):
            data = publish_progress(job)
        return DRFResponse(data, status=HTTP_200_OK)

    @action(detail=True, methods=("POST",), url_path="retry", url_name="retry")
    @rate_limit(scope=SCOPE_USER, limit=IMPORT_RETRY_RATE_LIMIT, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def retry(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Start a failed or cancelled import again."""
        self.check_object_permissions(request, kwargs["object"])
        token: str | None = acquire_import_lock(request.user.pk)
        if not token:
            raise ImportConflict
        try:
            with transaction.atomic():
                job: ImportJob = ImportJob.objects.select_for_update().get(
                    pk=kwargs["object"].pk
                )
                self.check_object_permissions(request, job)
                self.lock_user(request.user.pk)
                self.ensure_no_active_import(request.user.pk)
                job.status = ImportJob.STATUS_PENDING
                job.total = job.matched = job.failed = 0
                job.save()
            self.enqueue(job, token)
        except Exception:
            release_import_lock(request.user.pk, token)
            raise
        return self.get_drf_response(
            request=request,
            data=job,
            serializer_class=ImportJobStatusSerializer,
            status_code=HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=("POST",), url_path="cancel", url_name="cancel")
    @rate_limit(scope=SCOPE_USER, limit=IMPORT_CANCEL_RATE_LIMIT, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def cancel(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Cancel a pending or processing import."""
        self.check_object_permissions(request, kwargs["object"])
        with transaction.atomic():
            job: ImportJob = ImportJob.objects.select_for_update().get(
                pk=kwargs["object"].pk
            )
            self.check_object_permissions(request, job)
            job.status = ImportJob.STATUS_CANCELLED
            job.save()
        # The worker releases its own lease after observing cancellation.
        publish_progress(job)
        return self.get_drf_response(
            request=request,
            data=job,
            serializer_class=ImportJobStatusSerializer,
        )

    @action(
        detail=True,
        methods=("GET",),
        url_path="unmatched",
        url_name="unmatched",
    )
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def unmatched(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return CSV rows of the import that were not matched to a movie."""
        entries = (
            kwargs["object"]
            .unmatched_entries.filter(resolved_movie__isnull=True)
            .order_by("pk")
        )
        return self.paginated_list(request, entries, UnmatchedEntrySerializer)


class TasteProfileViewSet(OwnerListMixin, ViewSet):
    """Taste profile of the user: weights of genres and people."""

    permission_classes = (IsOwner, IsAdminOrSystemWrite)
    queryset = TasteProfile.objects.select_related("genre", "person")
    entity_name = gettext_lazy("Taste profile")

    def filter_profile(
        self, request: DRFRequest, filters: dict[str, Any]
    ) -> QuerySet[TasteProfile]:
        """Filters: ?kind=genre|person."""
        profile: QuerySet[TasteProfile] = self.get_owner_queryset(request)
        kind: str | None = filters.get("kind")
        if kind == "genre":
            profile = profile.filter(genre__isnull=False)
        elif kind == "person":
            profile = profile.filter(person__isnull=False)
        return profile

    @validate_serializer_data(serializer_class=TasteProfileFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the profile from Redis or build it from the database."""
        key: str = profile_key(request.user.pk)
        is_plain_request: bool = not request.query_params
        with transaction.atomic():
            self.lock_user(request.user.pk)
            data = cache.get(key) if is_plain_request else None
            if data is None:
                data = TasteProfileListSerializer(
                    self.filter_profile(request, kwargs["validated_data"]),
                    many=True,
                    context={"request": request},
                ).data
                if is_plain_request:
                    cache.set(key, data, timeout=CACHE_TTL)
        return DRFResponse(data, status=HTTP_200_OK)

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one profile entry."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=TasteProfileDetailSerializer,
        )

    @validate_serializer_data(serializer_class=TasteProfileCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a profile entry (staff only)."""
        entry: TasteProfile = self.save_entry(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=entry,
            serializer_class=TasteProfileCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    @validate_serializer_data(serializer_class=TasteProfileUpdateSerializer)
    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """Change a profile entry (staff only)."""
        entry: TasteProfile = self.save_entry(request, kwargs["serializer"])
        return self.get_drf_response(
            request=request,
            data=entry,
            serializer_class=TasteProfileUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=entity_name, owner_field="user"
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a profile entry (staff only)."""
        with transaction.atomic():
            self.lock_user(request.user.pk)
            kwargs["object"].delete()
            cache.delete(profile_key(request.user.pk))
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    def save_entry(
        self, request: DRFRequest, serializer: BaseSerializer
    ) -> TasteProfile:
        """Save the entry and drop the cached profile."""
        with transaction.atomic():
            self.lock_user(request.user.pk)
            entry: TasteProfile = serializer.save(user=request.user)
            cache.delete(profile_key(request.user.pk))
        return entry

    @action(
        detail=False,
        methods=("POST",),
        url_path="recalculate",
        url_name="recalculate",
        permission_classes=(IsOwner,),
    )
    @rate_limit(scope=SCOPE_USER, limit=RECALCULATE_RATE_LIMIT, period=PERIOD_MINUTE)
    def recalculate(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """Ask Celery to rebuild the taste profile from the ratings."""
        try:
            recalculate_taste_profile.delay(request.user.pk)
        except Exception as exc:
            raise QueueUnavailable from exc
        return DRFResponse(
            {"detail": gettext_lazy("Taste profile recalculation queued.")},
            status=HTTP_202_ACCEPTED,
        )
