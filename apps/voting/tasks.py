from collections import defaultdict

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.movies.models import Movie
from apps.preferences.models import TasteProfile, UserRating, WatchlistItem
from apps.rooms.models import Room, RoomMember
from apps.voting.caches import VotingCache
from apps.voting.models import Candidate, Result, Vote, VotingSession

CANDIDATES_PER_ROUND = 10
MOVIE_POOL_SIZE = 300


def _group_genre_weights(user_ids):
    totals = defaultdict(float)
    profiles = TasteProfile.objects.filter(
        user_id__in=user_ids,
        genre_id__isnull=False,
    ).values_list("genre_id", "weight")
    for genre_id, weight in profiles:
        totals[genre_id] += weight
    member_count = len(user_ids)
    return (
        {genre_id: totals[genre_id] / member_count for genre_id in totals}
        if member_count
        else {}
    )


def _translated_title(movie, language):
    if language in ("ru", "kk"):
        return getattr(movie, f"title_{language}", "") or movie.title
    return movie.title


def _cache_session_candidates(session):
    candidates = list(
        Candidate.objects.filter(session=session)
        .select_related("movie")
        .order_by("position")
    )
    for language in ("en", "ru", "kk"):
        VotingCache.set_candidates(
            session.pk,
            language,
            [
                {
                    "id": candidate.pk,
                    "movie_id": candidate.movie_id,
                    "title": _translated_title(candidate.movie, language),
                    "group_score": candidate.group_score,
                    "position": candidate.position,
                }
                for candidate in candidates
            ],
        )


@shared_task
def generate_candidates(session_id):
    session = (
        VotingSession.objects.select_related("room")
        .filter(pk=session_id, status=VotingSession.STATUS_PREPARING)
        .first()
    )
    if session is None:
        return 0

    user_ids = list(
        RoomMember.objects.filter(room_id=session.room_id).values_list(
            "user_id", flat=True
        )
    )
    if not user_ids:
        return _finish_empty_session(session)

    seen_movie_ids = set(
        UserRating.objects.filter(user_id__in=user_ids).values_list(
            "movie_id", flat=True
        )
    )
    seen_movie_ids.update(
        WatchlistItem.objects.filter(user_id__in=user_ids, is_watched=True).values_list(
            "movie_id", flat=True
        )
    )
    previously_selected_ids = Candidate.objects.filter(
        session__room_id=session.room_id,
    ).values_list("movie_id", flat=True)

    group_weights = _group_genre_weights(user_ids)
    movie_pool = (
        Movie.objects.exclude(pk__in=seen_movie_ids)
        .exclude(pk__in=previously_selected_ids)
        .prefetch_related("genres")
        .order_by("-popularity", "-tmdb_rating", "pk")[:MOVIE_POOL_SIZE]
    )
    ranked = []
    for movie in movie_pool:
        genre_ids = [genre.pk for genre in movie.genres.all()]
        if not genre_ids:
            continue
        score = sum(group_weights.get(genre_id, 0.0) for genre_id in genre_ids)
        score /= len(genre_ids)
        ranked.append((score, movie.popularity, movie.tmdb_rating, movie))
    ranked.sort(key=lambda item: (-item[0], -item[1], -item[2], item[3].pk))
    candidates = [
        Candidate(
            session=session,
            movie=movie,
            group_score=round(score, 3),
            position=position,
        )
        for position, (score, _, _, movie) in enumerate(
            ranked[:CANDIDATES_PER_ROUND],
            start=1,
        )
    ]
    if not candidates:
        return _finish_empty_session(session)

    with transaction.atomic():
        locked_session = VotingSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != VotingSession.STATUS_PREPARING:
            return 0
        Candidate.objects.bulk_create(candidates)
        locked_session.status = VotingSession.STATUS_ACTIVE
        locked_session.save(update_fields=("status", "updated_at"))
    _cache_session_candidates(locked_session)
    for candidate in candidates:
        VotingCache.client().hsetnx(
            VotingCache.tally_key(session.pk),
            str(candidate.pk),
            0,
        )
    VotingCache.client().expire(
        VotingCache.tally_key(session.pk),
        VotingCache.session_ttl(locked_session),
    )
    return len(candidates)


def _finish_empty_session(session):
    with transaction.atomic():
        locked_session = VotingSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != VotingSession.STATUS_PREPARING:
            return 0
        locked_session.status = VotingSession.STATUS_FINISHED
        locked_session.finished_at = timezone.now()
        locked_session.save(update_fields=("status", "finished_at", "updated_at"))
        Room.objects.filter(pk=locked_session.room_id).update(
            status=Room.STATUS_FINISHED
        )
    transaction.on_commit(lambda: notify_voting_result.delay(session.pk))
    return 0


@shared_task
def finalize_session(session_id):
    lock_token = VotingCache.acquire_finalize_lock(session_id)
    if lock_token is None:
        return None

    try:
        session = (
            VotingSession.objects.select_related("room").filter(pk=session_id).first()
        )
        if session is None or session.status != VotingSession.STATUS_ACTIVE:
            return None

        with transaction.atomic():
            locked_session = VotingSession.objects.select_for_update().get(
                pk=session.pk
            )
            if locked_session.status != VotingSession.STATUS_ACTIVE:
                return None
            candidates = list(
                Candidate.objects.filter(session=locked_session)
                .annotate(
                    likes=Count("votes", filter=Q(votes__value=Vote.VALUE_LIKE)),
                )
                .select_related("movie")
            )
            winner = max(
                candidates,
                key=lambda candidate: (
                    candidate.likes,
                    candidate.group_score,
                    -candidate.position,
                ),
                default=None,
            )
            has_winner = winner is not None and winner.likes > 0
            locked_session.status = VotingSession.STATUS_FINISHED
            locked_session.finished_at = timezone.now()
            locked_session.save(update_fields=("status", "finished_at", "updated_at"))

            if has_winner:
                Result.objects.create(
                    session=locked_session,
                    movie=winner.movie,
                    likes_count=winner.likes,
                )
                Room.objects.filter(pk=locked_session.room_id).update(
                    status=Room.STATUS_FINISHED
                )
                next_round = False
            else:
                next_round = locked_session.round_number < VotingSession.MAX_ROUNDS
                if not next_round:
                    Room.objects.filter(pk=locked_session.room_id).update(
                        status=Room.STATUS_FINISHED
                    )

        VotingCache.retain_final_tally(locked_session)
        VotingCache.clear_progress(
            locked_session.pk,
            RoomMember.objects.filter(room_id=session.room_id).values_list(
                "user_id",
                flat=True,
            ),
        )
        if next_round:
            transaction.on_commit(lambda: VotingSession.start(room=locked_session.room))
        else:
            transaction.on_commit(lambda: notify_voting_result.delay(locked_session.pk))
        return winner.movie_id if has_winner else None
    finally:
        VotingCache.release_finalize_lock(session_id, lock_token)


@shared_task
def notify_voting_result(session_id):
    session = VotingSession.objects.select_related("room").filter(pk=session_id).first()
    if session is None:
        return 0
    result = Result.objects.select_related("movie").filter(session=session).first()
    members = RoomMember.objects.filter(room_id=session.room_id).select_related("user")
    sent = 0
    for member in members:
        language = member.user.preferred_language
        with translation.override(language):
            if result is None:
                subject = gettext("No movie was chosen")
                if session.round_number >= VotingSession.MAX_ROUNDS:
                    message = gettext(
                        "No winner was found after %(rounds)s voting rounds."
                    ) % {"rounds": VotingSession.MAX_ROUNDS}
                else:
                    message = gettext("No movies were available for voting.")
            else:
                title = _translated_title(result.movie, language)
                subject = gettext("Tonight we watch")
                message = gettext(
                    'The room "%(room)s" has chosen: %(title)s (%(year)s).'
                ) % {
                    "room": session.room.name,
                    "title": title,
                    "year": result.movie.year,
                }
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [member.user.email],
        )
        sent += 1
    return sent


@shared_task
def finalize_expired_sessions():
    session_ids = list(
        VotingSession.objects.filter(
            status=VotingSession.STATUS_ACTIVE,
            expires_at__lte=timezone.now(),
        ).values_list("pk", flat=True)
    )
    for session_id in session_ids:
        finalize_session.delay(session_id)
    return len(session_ids)
