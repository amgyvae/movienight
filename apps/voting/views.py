from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import get_language, gettext, gettext_lazy
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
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
)
from rest_framework.viewsets import ViewSet

from apps.core.decorators import (
    find_queryset_object_by_query_pk,
    validate_serializer_data,
)
from apps.core.mixins import DRFResponseMixin
from apps.core.paginators import CustomPageNumberPagination
from apps.core.queue import enqueue, enqueue_after_commit
from apps.core.ratelimit import PERIOD_MINUTE, PERIOD_SECOND, SCOPE_USER, rate_limit
from apps.rooms.models import Room
from apps.voting.caches import VoteTallyCacheAccessor, invalidate_room_card
from apps.voting.models import (
    Candidate,
    Result,
    Vote,
    VotingSession,
    localized_movie_title,
)
from apps.voting.permissions import IsSessionMember, IsSessionRoomOwner, IsVoteOwner
from apps.voting.serializers import (
    CandidateCreateSerializer,
    CandidateDetailSerializer,
    CandidateFilterSerializer,
    CandidateListSerializer,
    ResultDetailSerializer,
    ResultListSerializer,
    VoteCreateSerializer,
    VoteDetailSerializer,
    VoteFilterSerializer,
    VoteListSerializer,
    VoteUpdateSerializer,
    VotingSessionCreateSerializer,
    VotingSessionDetailSerializer,
    VotingSessionFilterSerializer,
    VotingSessionListSerializer,
    VotingSessionUpdateSerializer,
)
from apps.voting.tasks import finalize_session


def lock_session(session_id: int) -> VotingSession:
    """Get the session and lock its row until the end of the transaction."""
    return get_object_or_404(VotingSession.objects.select_for_update(), pk=session_id)


def require_open_for_voting(session: VotingSession) -> None:
    """Raise a 400 error when votes can no longer change."""
    if not session.is_open_for_voting:
        raise ValidationError({"detail": gettext("The session is not active.")})


def invalidate_tally(candidate_id: int) -> None:
    """Drop the cached score of the candidate after the transaction."""
    transaction.on_commit(
        lambda: VoteTallyCacheAccessor.delete_many([candidate_id]), robust=True
    )


def save_vote(
    request: DRFRequest, candidate: Candidate, value: str
) -> tuple[Vote, bool]:
    """Create a vote or update the user's existing vote for the candidate."""
    with transaction.atomic():
        session = lock_session(candidate.session_id)
        require_open_for_voting(session)
        if not session.room.members.filter(user=request.user).exists():
            raise ValidationError(
                {"detail": gettext("You are not a member of this room.")}
            )
        candidate = get_object_or_404(session.candidates.all(), pk=candidate.pk)
        vote, created = Vote.objects.update_or_create(
            user=request.user, candidate=candidate, defaults={"value": value}
        )
        invalidate_tally(candidate.pk)
        if created:
            members = session.room.members.all()
            expected = session.candidates.count() * members.count()
            votes = Vote.objects.filter(
                candidate__session=session, user_id__in=members.values("user_id")
            ).count()
            if expected and votes == expected:
                enqueue_after_commit(finalize_session, session.pk)
    return vote, created


class VotingSessionViewSet(DRFResponseMixin, ViewSet):
    """Rounds of voting in my rooms."""

    OWNER_ACTIONS = ("partial_update", "destroy", "finish")

    queryset = VotingSession.objects.select_related("room")
    permission_classes = (IsSessionMember,)

    def get_permissions(self) -> list[BasePermission]:
        """Only the owner of the room manages the session."""
        if self.action in self.OWNER_ACTIONS:
            return [IsSessionRoomOwner()]
        return super().get_permissions()

    @validate_serializer_data(serializer_class=VotingSessionFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the sessions of my rooms. ?room= filters by room."""
        sessions: QuerySet[VotingSession] = self.queryset.filter(
            room__members__user=request.user
        ).order_by("-created_at")
        if "room" in kwargs["validated_data"]:
            sessions = sessions.filter(room_id=kwargs["validated_data"]["room"])
        return self.get_drf_response(
            request=request,
            data=sessions,
            serializer_class=VotingSessionListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one session."""
        self.check_object_permissions(request, kwargs["object"])
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=VotingSessionDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=2, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=VotingSessionCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """One more round in a finished room. The first round is rooms/<id>/start."""
        room: Room = kwargs["validated_data"]["room"]
        try:
            session = VotingSession.start(room=room)
        except ValueError as error:
            return DRFResponse(data={"detail": str(error)}, status=HTTP_400_BAD_REQUEST)
        return self.get_drf_response(
            request=request,
            data=session,
            serializer_class=VotingSessionCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    @validate_serializer_data(serializer_class=VotingSessionUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Move the deadline of a running session."""
        self.check_object_permissions(request, kwargs["object"])
        with transaction.atomic():
            session = lock_session(kwargs["object"].pk)
            if session.status == VotingSession.STATUS_FINISHED:
                raise ValidationError(
                    {"detail": gettext("The session is already finished.")}
                )
            serializer = kwargs["serializer"]
            serializer.instance = session
            session = serializer.save()
        return self.get_drf_response(
            request=request,
            data=session,
            serializer_class=VotingSessionUpdateSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Cancel a session: the room goes back to collecting members."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        with transaction.atomic():
            room = get_object_or_404(
                Room.objects.select_for_update(), pk=session.room_id
            )
            session = lock_session(session.pk)
            if session.status == VotingSession.STATUS_FINISHED:
                raise ValidationError(
                    {"detail": gettext("A finished session cannot be deleted.")}
                )
            candidate_ids = list(session.candidates.values_list("pk", flat=True))
            room.status = Room.STATUS_OPEN
            room.save(update_fields=("status", "updated_at"))
            session.delete()
            transaction.on_commit(
                lambda: VoteTallyCacheAccessor.delete_many(candidate_ids), robust=True
            )
            transaction.on_commit(lambda: invalidate_room_card(room.pk), robust=True)
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(methods=("GET",), detail=True)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def candidates(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the candidate movies of the session."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        return self.get_drf_response(
            request=request,
            data=session.candidates.select_related("movie").prefetch_related(
                "movie__genres"
            ),
            serializer_class=CandidateListSerializer,
            many=True,
        )

    @action(methods=("GET",), detail=True)
    @rate_limit(scope=SCOPE_USER, limit=10, period=PERIOD_SECOND)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def next(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the next candidate that the user has not voted for."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        if session.status != VotingSession.STATUS_ACTIVE:
            raise ValidationError({"detail": gettext("The session is not active.")})
        if session.expires_at <= timezone.now():
            enqueue(finalize_session, session.pk, expired_only=True)
            return DRFResponse(
                {"detail": gettext("Voting expired and is being finalized.")},
                status=HTTP_202_ACCEPTED,
            )
        voted = Vote.objects.filter(user=request.user).values("candidate_id")
        candidate = (
            session.candidates.exclude(pk__in=voted)
            .select_related("movie")
            .order_by("position", "pk")
            .first()
        )
        if candidate is None:
            return DRFResponse({"waiting": True})
        return DRFResponse(
            {
                "waiting": False,
                "candidate": candidate.pk,
                "movie": candidate.movie_id,
                "title": localized_movie_title(candidate.movie, get_language() or "en"),
                "group_score": candidate.group_score,
                "position": candidate.position,
            }
        )

    @action(methods=("POST",), detail=True)
    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_SECOND)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def vote(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Save the vote of the user for a candidate of the session."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        serializer = VoteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        candidate = serializer.validated_data["candidate"]
        if candidate.session_id != session.pk:
            raise ValidationError(
                {"candidate": gettext("Candidate does not belong to this session.")}
            )
        vote, created = save_vote(
            request, candidate, serializer.validated_data["value"]
        )
        return self.get_drf_response(
            request=request,
            data=vote,
            serializer_class=VoteCreateSerializer,
            status_code=HTTP_201_CREATED if created else HTTP_200_OK,
        )

    @action(
        methods=("GET",),
        detail=True,
        url_path="tally",
        url_name="tally",
    )
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def tally(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Read cached scores and rebuild any missing entries."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        candidates: list[Candidate] = list(session.candidates.select_related("movie"))
        scores: dict[int, int] = VoteTallyCacheAccessor.get_many(
            session.pk, (c.pk for c in candidates)
        )
        data: list[dict[str, Any]] = [
            {
                "candidate": c.id,
                "movie": localized_movie_title(c.movie, get_language() or "en"),
                "score": scores.get(c.id, 0),
            }
            for c in candidates
        ]
        data.sort(key=lambda item: item["score"], reverse=True)
        return DRFResponse(data=data, status=HTTP_200_OK)

    @action(
        methods=("POST",),
        detail=True,
        url_path="finish",
        url_name="finish",
    )
    @rate_limit(scope=SCOPE_USER, limit=2, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def finish(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Finish the voting now, without waiting for the deadline."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        if session.status != VotingSession.STATUS_ACTIVE:
            return DRFResponse(
                data={"detail": gettext("The session is not active.")},
                status=HTTP_400_BAD_REQUEST,
            )
        enqueue(finalize_session, session.id)
        return DRFResponse(
            data={"detail": gettext("The votes are being counted.")},
            status=HTTP_202_ACCEPTED,
        )

    @action(
        methods=("GET",),
        detail=True,
        url_path="result",
        url_name="result",
    )
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Session")
    )
    def result(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the winner of the session."""
        session: VotingSession = kwargs["object"]
        self.check_object_permissions(request, session)
        result: Result | None = (
            Result.objects.select_related("movie")
            .prefetch_related("movie__genres")
            .filter(session=session)
            .first()
        )
        if result is None:
            detail = gettext("There is no result yet.")
            if session.status == VotingSession.STATUS_FINISHED:
                detail = gettext("No winner was selected in this round.")
            return DRFResponse(
                data={"detail": detail},
                status=HTTP_404_NOT_FOUND,
            )
        return self.get_drf_response(
            request=request,
            data=result,
            serializer_class=ResultListSerializer,
        )


class CandidateViewSet(DRFResponseMixin, ViewSet):
    """Movies of a session. Celery chooses them, the owner can add more."""

    queryset = Candidate.objects.select_related("session__room", "movie")
    permission_classes = (IsSessionMember,)

    def get_permissions(self) -> list[BasePermission]:
        """Only the owner of the room adds or removes candidates."""
        if self.action in ("create", "destroy"):
            return [IsSessionRoomOwner()]
        return super().get_permissions()

    @validate_serializer_data(serializer_class=CandidateFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return candidates of my sessions. ?session= filters by session."""
        candidates: QuerySet[Candidate] = (
            self.queryset.filter(session__room__members__user=request.user)
            .prefetch_related("movie__genres")
            .order_by("session_id", "position")
        )
        if "session" in kwargs["validated_data"]:
            candidates = candidates.filter(
                session_id=kwargs["validated_data"]["session"]
            )
        return self.get_drf_response(
            request=request,
            data=candidates,
            serializer_class=CandidateListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Candidate")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one candidate."""
        self.check_object_permissions(request, kwargs["object"])
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=CandidateDetailSerializer,
        )

    @validate_serializer_data(serializer_class=CandidateCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """The owner adds a movie at the end of the list."""
        data = kwargs["validated_data"]
        self.check_object_permissions(request, data["session"])
        with transaction.atomic():
            session = lock_session(data["session"].pk)
            require_open_for_voting(session)
            if session.candidates.filter(movie=data["movie"]).exists():
                raise ValidationError(
                    {"movie": gettext("This movie is already a candidate.")}
                )
            last_position = (
                session.candidates.order_by("-position")
                .values_list("position", flat=True)
                .first()
                or 0
            )
            candidate = kwargs["serializer"].save(
                session=session, position=last_position + 1
            )
        return self.get_drf_response(
            request=request,
            data=candidate,
            serializer_class=CandidateCreateSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Candidate")
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """The owner removes a movie while the session is running."""
        candidate: Candidate = kwargs["object"]
        self.check_object_permissions(request, candidate)
        with transaction.atomic():
            session = lock_session(candidate.session_id)
            require_open_for_voting(session)
            candidate = get_object_or_404(session.candidates.all(), pk=candidate.pk)
            candidate_id = candidate.pk
            candidate.delete()
            invalidate_tally(candidate_id)
        return DRFResponse(status=HTTP_204_NO_CONTENT)


class VoteViewSet(DRFResponseMixin, ViewSet):
    """Read, cast, change and revoke my votes."""

    queryset = Vote.objects.select_related("candidate__session")
    permission_classes = (IsVoteOwner,)

    @validate_serializer_data(serializer_class=VoteFilterSerializer)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return my votes. ?session= filters by session."""
        votes: QuerySet[Vote] = self.queryset.filter(user=request.user).order_by(
            "-created_at"
        )
        if "session" in kwargs["validated_data"]:
            votes = votes.filter(
                candidate__session_id=kwargs["validated_data"]["session"]
            )
        return self.get_drf_response(
            request=request,
            data=votes,
            serializer_class=VoteListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Vote")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one of my votes."""
        vote: Vote = kwargs["object"]
        self.check_object_permissions(request, vote)
        return self.get_drf_response(
            request=request,
            data=vote,
            serializer_class=VoteDetailSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=60, period=PERIOD_MINUTE)
    @validate_serializer_data(serializer_class=VoteCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Like or dislike a candidate."""
        data = kwargs["validated_data"]
        vote, created = save_vote(request, data["candidate"], data["value"])
        return self.get_drf_response(
            request=request,
            data=vote,
            serializer_class=VoteCreateSerializer,
            status_code=HTTP_201_CREATED if created else HTTP_200_OK,
        )

    @rate_limit(scope=SCOPE_USER, limit=60, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Vote")
    )
    @validate_serializer_data(serializer_class=VoteUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Change my mind: like -> dislike moves the score by 2."""
        vote: Vote = kwargs["object"]
        self.check_object_permissions(request, vote)
        with transaction.atomic():
            session = lock_session(vote.candidate.session_id)
            require_open_for_voting(session)
            serializer = kwargs["serializer"]
            serializer.instance = get_object_or_404(Vote, pk=vote.pk)
            vote = serializer.save()
            invalidate_tally(vote.candidate_id)
        return self.get_drf_response(
            request=request,
            data=vote,
            serializer_class=VoteUpdateSerializer,
        )

    @rate_limit(scope=SCOPE_USER, limit=60, period=PERIOD_MINUTE)
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Vote")
    )
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Take my vote back."""
        vote: Vote = kwargs["object"]
        self.check_object_permissions(request, vote)
        with transaction.atomic():
            session = lock_session(vote.candidate.session_id)
            require_open_for_voting(session)
            vote = get_object_or_404(Vote, pk=vote.pk)
            vote.delete()
            invalidate_tally(vote.candidate_id)
        return DRFResponse(status=HTTP_204_NO_CONTENT)


class ResultViewSet(DRFResponseMixin, ViewSet):
    """Winners of my rooms. Results are written only by Celery (read-only)."""

    queryset = Result.objects.select_related("session__room", "movie")
    permission_classes = (IsSessionMember,)

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """History of the movies chosen in my rooms."""
        return self.get_drf_response(
            request=request,
            data=self.queryset.filter(session__room__members__user=request.user)
            .prefetch_related("movie__genres")
            .order_by("-created_at"),
            serializer_class=ResultListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Result")
    )
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one result."""
        result: Result = kwargs["object"]
        self.check_object_permissions(request, result)
        return self.get_drf_response(
            request=request,
            data=result,
            serializer_class=ResultDetailSerializer,
        )
