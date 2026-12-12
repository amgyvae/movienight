"""Bounded CSV imports and idempotent profile rebuilding."""

import csv
import io
import logging
import math
from collections import defaultdict
from datetime import date

from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

from apps.movies.models import Movie
from apps.preferences.caches import (
    acquire_import_lock,
    profile_key,
    publish_progress,
    refresh_import_lock,
    release_import_lock,
)
from apps.preferences.models import ImportJob, TasteProfile, UnmatchedEntry, UserRating

logger = logging.getLogger(__name__)
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20000
ACTIVE_STATUSES = (ImportJob.STATUS_PENDING, ImportJob.STATUS_PROCESSING)


class ImportLeaseLostError(Exception):
    """The lock of the import was lost, so the worker must stop."""

    pass


def match_movie(title: str, year: int) -> tuple[Movie | None, str]:
    """Find exactly one movie by title and year; else return the reason."""
    matches = list(
        Movie.objects.filter(
            Q(title__iexact=title)
            | Q(original_title__iexact=title)
            | Q(title_ru__iexact=title)
            | Q(title_kk__iexact=title),
            year=year,
        )[:2]
    )
    if len(matches) == 1:
        return matches[0], ""
    reason = (
        UnmatchedEntry.REASON_AMBIGUOUS if matches else UnmatchedEntry.REASON_NOT_FOUND
    )
    return None, reason


def parse_row(row: dict[str, str]) -> tuple:
    """Read one CSV row: title, year, rating, date, review and error reason."""
    title = (row.get("Name") or "").strip()
    year = None
    rating = None
    watched_at = None
    review = row.get("Review") or ""
    try:
        year = int(row.get("Year") or "")
        rating = float(row.get("Rating") or "")
        watched = row.get("Watched Date") or row.get("Date")
        if watched:
            watched_at = date.fromisoformat(watched)
        if (
            not title
            or len(title) > 255
            or not 1 <= year <= 9999
            or not math.isfinite(rating)
            or not 0.5 <= rating <= 5
            or rating * 2 != int(rating * 2)
        ):
            raise ValueError
    except (ValueError, TypeError):
        return title[:255], None, None, None, review, UnmatchedEntry.REASON_INVALID
    return title, year, rating, watched_at, review, ""


def save_imported_rating(
    job: ImportJob,
    movie: Movie,
    raw_rating: float,
    watched_at: date | None = None,
    review: str = "",
) -> None:
    """Save the rating of the file unless a manual rating exists."""
    existing = UserRating.objects.filter(user_id=job.user_id, movie=movie).first()
    # An explicit manual rating takes precedence over a file import.
    if existing and existing.source == UserRating.SOURCE_MANUAL:
        return
    UserRating.objects.update_or_create(
        user_id=job.user_id,
        movie=movie,
        defaults={
            "raw_rating": raw_rating,
            "normalized_rating": raw_rating * 2,
            "source": UserRating.SOURCE_LETTERBOXD,
            "watched_at": watched_at,
            "review": review,
        },
    )


@shared_task(time_limit=3300, soft_time_limit=3240)
def process_import_job(job_id: int, lock_token: str | None = None) -> None:
    """Read the CSV file of the job and save the matched ratings."""
    job = ImportJob.objects.filter(pk=job_id).first()
    if job is None:
        return
    token = lock_token or acquire_import_lock(job.user_id)
    if not token:
        return
    claimed = False
    try:
        if not refresh_import_lock(job.user_id, token):
            return
        with transaction.atomic():
            job = ImportJob.objects.select_for_update().get(pk=job_id)
            if job.status != ImportJob.STATUS_PENDING:
                return
            claimed = True
            if job.source != UserRating.SOURCE_LETTERBOXD:
                raise ValueError("Only Letterboxd imports are supported")
            job.status = ImportJob.STATUS_PROCESSING
            job.total = job.matched = job.failed = 0
            job.save()
            job.unmatched_entries.all().delete()
        publish_progress(job)
        with job.file.open("rb") as source:
            content = source.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("CSV exceeds the import size limit")
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        if not {"Name", "Year", "Rating"}.issubset(reader.fieldnames or []):
            raise ValueError("Missing required CSV columns")
        rows = []
        for row in reader:
            rows.append(row)
            if len(rows) > MAX_ROWS:
                raise ValueError("Too many CSV rows")
        ImportJob.objects.filter(pk=job_id).update(total=len(rows))
        for row in rows:
            if not refresh_import_lock(job.user_id, token):
                raise ImportLeaseLostError
            with transaction.atomic():
                job = ImportJob.objects.select_for_update().get(pk=job_id)
                if job.status != ImportJob.STATUS_PROCESSING:
                    return
                title, year, rating, watched_at, review, reason = parse_row(row)
                movie = None
                if not reason:
                    movie, reason = match_movie(title, year)
                if movie:
                    # Serialize with profile rebuilding and other rating writes.
                    get_user_model().objects.select_for_update().get(pk=job.user_id)
                    save_imported_rating(job, movie, rating, watched_at, review)
                    job.matched += 1
                    cache.delete(profile_key(job.user_id))
                else:
                    UnmatchedEntry.objects.create(
                        job=job,
                        title=title,
                        year=year,
                        raw_rating=rating,
                        reason=reason,
                        watched_at=watched_at,
                        review=review,
                    )
                    job.failed += 1
                job.save()
            publish_progress(job)
        with transaction.atomic():
            job = ImportJob.objects.select_for_update().get(pk=job_id)
            if job.status != ImportJob.STATUS_CANCELLED:
                job.status = ImportJob.STATUS_COMPLETED
                job.save()
        publish_progress(job)
    except Exception:
        logger.exception("Import job %s failed", job_id)
        ImportJob.objects.filter(pk=job_id, status__in=ACTIVE_STATUSES).update(
            status=ImportJob.STATUS_FAILED,
        )
        job.refresh_from_db()
        publish_progress(job)
    finally:
        if claimed or job.status == ImportJob.STATUS_CANCELLED or lock_token is None:
            release_import_lock(job.user_id, token)
        if claimed:
            # Also rebuild for partial imports that were cancelled or failed.
            recalculate_taste_profile.delay(job.user_id)


@shared_task
def recalculate_taste_profile(user_id: int) -> int:
    """Rebuild the taste profile of the user from the ratings."""
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().filter(pk=user_id).first()
        if user is None:
            return 0
        weights = defaultdict(list)
        ratings = (
            UserRating.objects.filter(user_id=user_id)
            .select_related("movie")
            .prefetch_related("movie__genres", "movie__people")
        )
        for rating in ratings:
            weight = rating.normalized_rating / 5 - 1
            for genre in rating.movie.genres.all():
                weights[("genre", genre.pk)].append(weight)
            for person in rating.movie.people.all():
                weights[("person", person.pk)].append(weight)
        TasteProfile.objects.filter(user_id=user_id).delete()
        profiles = TasteProfile.objects.bulk_create(
            [
                TasteProfile(
                    user_id=user_id,
                    **{f"{kind}_id": pk},
                    weight=sum(values) / len(values),
                )
                for (kind, pk), values in weights.items()
            ]
        )
        cache.delete(profile_key(user_id))
    return len(profiles)


@shared_task(time_limit=3300, soft_time_limit=3240)
def retry_unmatched_entries() -> int:
    """Hourly: retry a bounded batch against films added to the local catalog."""
    user_ids = list(
        UnmatchedEntry.objects.filter(
            resolved_movie__isnull=True,
            reason__in=(
                UnmatchedEntry.REASON_NOT_FOUND,
                UnmatchedEntry.REASON_AMBIGUOUS,
            ),
            job__status=ImportJob.STATUS_COMPLETED,
        )
        .values_list("job__user_id", flat=True)
        .distinct()[:100]
    )
    resolved = 0
    for user_id in user_ids:
        token = acquire_import_lock(user_id)
        if not token:
            continue
        changed = False
        try:
            if ImportJob.objects.filter(
                user_id=user_id, status__in=ACTIVE_STATUSES
            ).exists():
                continue
            entry_ids = list(
                UnmatchedEntry.objects.filter(
                    job__user_id=user_id,
                    job__status=ImportJob.STATUS_COMPLETED,
                    resolved_movie__isnull=True,
                    reason__in=(
                        UnmatchedEntry.REASON_NOT_FOUND,
                        UnmatchedEntry.REASON_AMBIGUOUS,
                    ),
                )
                .order_by("pk")
                .values_list("pk", flat=True)[:1000]
            )
            for entry_id in entry_ids:
                if not refresh_import_lock(user_id, token):
                    break
                with transaction.atomic():
                    entry = (
                        UnmatchedEntry.objects.select_for_update()
                        .select_related("job")
                        .get(pk=entry_id)
                    )
                    if entry.resolved_movie_id or entry.raw_rating is None:
                        continue
                    movie, reason = match_movie(entry.title, entry.year)
                    if not movie:
                        if entry.reason != reason:
                            entry.reason = reason
                            entry.save()
                        continue
                    job = ImportJob.objects.select_for_update().get(pk=entry.job_id)
                    get_user_model().objects.select_for_update().get(pk=user_id)
                    save_imported_rating(
                        job, movie, entry.raw_rating, entry.watched_at, entry.review
                    )
                    entry.resolved_movie = movie
                    entry.save()
                    job.matched += 1
                    job.failed = max(0, job.failed - 1)
                    job.save()
                    cache.delete(profile_key(user_id))
                publish_progress(job)
                changed = True
                resolved += 1
        finally:
            release_import_lock(user_id, token)
            if changed:
                recalculate_taste_profile.delay(user_id)
    return resolved
