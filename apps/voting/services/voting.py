from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.voting.caches import VotingCache
from apps.voting.models import Candidate, Result, Vote, VotingSession

VOTE_VALUES = {Vote.VALUE_LIKE, Vote.VALUE_DISLIKE}


def _validate_active_session(session):
    if (
        session.status != VotingSession.STATUS_ACTIVE
        or session.expires_at <= timezone.now()
    ):
        raise ValidationError(_("The voting session is not active."))


def _validate_member(session, user):
    if not session.room.members.filter(user=user).exists():
        raise ValidationError(_("You are not a member of this room."))


def get_next_candidate(session, user):
    if (
        session.status != VotingSession.STATUS_ACTIVE
        or session.expires_at <= timezone.now()
    ):
        return None
    voted_ids = set(
        Vote.objects.filter(
            candidate__session=session,
            user=user,
        ).values_list("candidate_id", flat=True)
    )
    progress_key = VotingCache.progress_key(session.pk, user.pk)
    cached_ids = VotingCache.get_progress(session.pk, user.pk)
    if {str(candidate_id) for candidate_id in voted_ids} != cached_ids:
        client = VotingCache.client()
        client.delete(progress_key)
        if voted_ids:
            client.sadd(progress_key, *voted_ids)
            client.expire(
                progress_key,
                max(1, int((session.expires_at - timezone.now()).total_seconds())),
            )
    return (
        session.candidates.exclude(pk__in=voted_ids).order_by("position", "pk").first()
    )


def cast_vote(session, candidate_id, user, value):
    if value not in VOTE_VALUES:
        raise ValidationError(_("Choose like or dislike."))
    try:
        candidate_id = int(candidate_id)
    except (TypeError, ValueError) as error:
        raise ValidationError(_("A valid candidate is required.")) from error

    VotingCache.ensure_tally(session)
    with transaction.atomic():
        locked_session = VotingSession.objects.select_for_update().get(pk=session.pk)
        _validate_active_session(locked_session)
        _validate_member(locked_session, user)
        candidate = Candidate.objects.filter(
            pk=candidate_id,
            session=locked_session,
        ).first()
        if candidate is None:
            raise ValidationError(_("Candidate does not belong to this session."))
        vote, created = Vote.objects.get_or_create(
            candidate=candidate,
            user=user,
            defaults={"value": value},
        )
        if not created:
            raise ValidationError(_("You have already voted for this movie."))
        if value == Vote.VALUE_LIKE:
            transaction.on_commit(
                lambda: VotingCache.change_tally(locked_session, candidate.pk, 1)
            )
        transaction.on_commit(
            lambda: VotingCache.mark_voted(locked_session, user.pk, candidate.pk)
        )

        candidate_count = locked_session.candidates.count()
        member_count = locked_session.room.members.count()
        vote_count = Vote.objects.filter(
            candidate__session=locked_session,
            user__in=locked_session.room.members.values("user_id"),
        ).count()
        if (
            candidate_count
            and member_count
            and vote_count == candidate_count * member_count
        ):
            from apps.voting.tasks import finalize_session

            transaction.on_commit(lambda: finalize_session.delay(locked_session.pk))
    return vote


def change_vote(vote, value):
    if value not in VOTE_VALUES:
        raise ValidationError(_("Choose like or dislike."))
    session_id = vote.candidate.session_id
    session = vote.candidate.session
    VotingCache.ensure_tally(session)
    with transaction.atomic():
        locked_session = VotingSession.objects.select_for_update().get(pk=session_id)
        _validate_active_session(locked_session)
        locked_vote = (
            Vote.objects.select_for_update()
            .select_related("candidate__session")
            .get(pk=vote.pk)
        )
        if locked_vote.user_id != vote.user_id:
            raise ValidationError(_("You cannot change this vote."))
        previous_value = locked_vote.value
        locked_vote.value = value
        locked_vote.save(update_fields=("value", "updated_at"))
        delta = int(value == Vote.VALUE_LIKE) - int(previous_value == Vote.VALUE_LIKE)
        if delta:
            transaction.on_commit(
                lambda: VotingCache.change_tally(
                    locked_session,
                    locked_vote.candidate_id,
                    delta,
                )
            )
    return locked_vote


def revoke_vote(vote):
    session_id = vote.candidate.session_id
    session = vote.candidate.session
    VotingCache.ensure_tally(session)
    with transaction.atomic():
        locked_session = VotingSession.objects.select_for_update().get(pk=session_id)
        _validate_active_session(locked_session)
        locked_vote = (
            Vote.objects.select_for_update()
            .select_related("candidate__session")
            .get(pk=vote.pk)
        )
        if locked_vote.user_id != vote.user_id:
            raise ValidationError(_("You cannot change this vote."))
        candidate_id = locked_vote.candidate_id
        user_id = locked_vote.user_id
        was_like = locked_vote.value == Vote.VALUE_LIKE
        locked_vote.delete()
        if was_like:
            transaction.on_commit(
                lambda: VotingCache.change_tally(
                    locked_session,
                    candidate_id,
                    -1,
                )
            )
        transaction.on_commit(
            lambda: VotingCache.unmark_voted(
                locked_session,
                user_id,
                candidate_id,
            )
        )


def finalize_voting_session(session):
    from apps.voting.tasks import finalize_session

    finalize_session.delay(session.pk)
    return Result.objects.filter(session=session).first()


def start_session(room):
    return VotingSession.start(room)
