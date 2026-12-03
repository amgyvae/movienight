from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import get_language, gettext
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.rooms.models import Room
from apps.voting.caches import VotingCache
from apps.voting.models import Candidate, Result, Vote, VotingSession
from apps.voting.permissions import (
    CanVote,
    IsRoomOwnerOrAdmin,
    IsSessionParticipant,
    ResultReadOnly,
)
from apps.voting.ratelimit import (
    PERIOD_MINUTE,
    PERIOD_SECOND,
    SCOPE_USER,
    SCOPE_USER_OR_IP,
    rate_limit,
)
from apps.voting.serializers import (
    CandidateCreateSerializer,
    CandidateSerializer,
    CandidateUpdateSerializer,
    ResultManageSerializer,
    ResultSerializer,
    VoteSerializer,
    VoteUpdateSerializer,
    VotingSessionCreateSerializer,
    VotingSessionSerializer,
)
from apps.voting.services.voting import (
    cast_vote,
    change_vote,
    get_next_candidate,
    revoke_vote,
)
from apps.voting.tasks import finalize_session


def _session_title(candidate, language):
    cached = VotingCache.get_candidates(candidate.session_id, language)
    if cached is None:
        candidates = list(
            Candidate.objects.filter(session_id=candidate.session_id)
            .select_related("movie")
            .order_by("position")
        )
        cached = [
            {
                "id": item.pk,
                "movie_id": item.movie_id,
                "title": (
                    getattr(item.movie, f"title_{language}", "")
                    if language in ("ru", "kk")
                    else ""
                )
                or item.movie.title,
                "group_score": item.group_score,
                "position": item.position,
            }
            for item in candidates
        ]
        VotingCache.set_candidates(candidate.session_id, language, cached)
    for item in cached:
        if item["id"] == candidate.pk:
            return item["title"]
    return candidate.movie.title


class VotingSessionViewSet(viewsets.ModelViewSet):
    queryset = VotingSession.objects.select_related("room")
    serializer_class = VotingSessionSerializer
    permission_classes = (IsSessionParticipant,)

    def get_queryset(self):
        sessions = self.queryset
        if self.request.user.is_staff:
            visible_sessions = sessions
        else:
            visible_sessions = sessions.filter(
                Q(room__owner=self.request.user)
                | Q(room__members__user=self.request.user)
            ).distinct()
        room_id = self.request.query_params.get("room", "")
        if room_id.isdigit():
            return visible_sessions.filter(room_id=room_id)
        return visible_sessions

    def get_permissions(self):
        if self.action in ("create", "destroy"):
            return [permissions.IsAdminUser()]
        if self.action in ("partial_update", "finish"):
            return [IsRoomOwnerOrAdmin()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action == "create":
            return VotingSessionCreateSerializer
        return super().get_serializer_class()

    @rate_limit(scope=SCOPE_USER, limit=2, period=PERIOD_MINUTE)
    def partial_update(self, request, *args, **kwargs):
        session = self.get_object()
        if session.status != VotingSession.STATUS_ACTIVE:
            return Response(
                {"detail": gettext("The voting session is not active.")},
                status=status.HTTP_409_CONFLICT,
            )
        finalize_session.delay(session.pk)
        return Response(
            {"detail": gettext("Voting is being finalized.")},
            status=status.HTTP_202_ACCEPTED,
        )

    def destroy(self, request, *args, **kwargs):
        session = self.get_object()
        with transaction.atomic():
            locked_session = VotingSession.objects.select_for_update().get(
                pk=session.pk
            )
            candidate_ids = list(locked_session.candidates.values_list("pk", flat=True))
            user_ids = list(
                Vote.objects.filter(candidate__session=locked_session)
                .values_list("user_id", flat=True)
                .distinct()
            )
            Room.objects.filter(pk=locked_session.room_id).update(
                status=Room.STATUS_OPEN
            )
            locked_session.delete()
            transaction.on_commit(
                lambda: VotingCache.clear_session(
                    locked_session.pk,
                    candidate_ids,
                    user_ids,
                )
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=("get",))
    def candidates(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        candidates = session.candidates.select_related("movie").order_by("position")
        return Response(CandidateSerializer(candidates, many=True).data)

    @action(detail=True, methods=("get",))
    @rate_limit(scope=SCOPE_USER, limit=10, period=PERIOD_SECOND)
    def next(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        if session.status != VotingSession.STATUS_ACTIVE:
            return Response(
                {"detail": gettext("The voting session is not active.")},
                status=status.HTTP_409_CONFLICT,
            )
        if session.expires_at <= timezone.now():
            finalize_session.delay(session.pk)
            return Response(
                {"detail": gettext("Voting expired and is being finalized.")},
                status=status.HTTP_202_ACCEPTED,
            )
        candidate = get_next_candidate(session, request.user)
        if candidate is None:
            return Response({"waiting": True})
        language = (get_language() or "en").split("-")[0]
        return Response(
            {
                "waiting": False,
                "candidate": candidate.pk,
                "movie": candidate.movie_id,
                "title": _session_title(candidate, language),
                "group_score": candidate.group_score,
                "position": candidate.position,
            }
        )

    @action(detail=True, methods=("post",))
    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_SECOND)
    def vote(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        serializer = VoteSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["candidate"].session_id != session.pk:
            raise ValidationError(
                {"candidate": gettext("Candidate does not belong to this session.")}
            )
        try:
            vote = cast_vote(
                session,
                serializer.validated_data["candidate"].pk,
                request.user,
                serializer.validated_data["value"],
            )
        except ValidationError as error:
            raise ValidationError(error.messages) from error
        return Response(VoteSerializer(vote).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("get",))
    def tally(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        scores = VotingCache.get_tally(session)
        language = (get_language() or "en").split("-")[0]
        candidates = session.candidates.select_related("movie").order_by("position")
        data = [
            {
                "candidate": candidate.pk,
                "movie": candidate.movie_id,
                "title": _session_title(candidate, language),
                "likes_count": scores.get(candidate.pk, 0),
            }
            for candidate in candidates
        ]
        data.sort(key=lambda item: (-item["likes_count"], item["candidate"]))
        return Response(data)

    @action(detail=True, methods=("post",))
    @rate_limit(scope=SCOPE_USER, limit=2, period=PERIOD_MINUTE)
    def finish(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        if session.status != VotingSession.STATUS_ACTIVE:
            return Response(
                {"detail": gettext("The voting session is not active.")},
                status=status.HTTP_409_CONFLICT,
            )
        finalize_session.delay(session.pk)
        return Response(
            {"detail": gettext("Voting is being finalized.")},
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=("get",))
    @rate_limit(scope=SCOPE_USER_OR_IP, limit=30, period=PERIOD_MINUTE)
    def result(self, request, pk=None):
        session = self.get_object()
        self.check_object_permissions(request, session)
        if session.status != VotingSession.STATUS_FINISHED:
            return Response(
                {"detail": gettext("The voting session is not finished yet.")},
                status=status.HTTP_409_CONFLICT,
            )
        result = Result.objects.select_related("movie").filter(session=session).first()
        if result is None:
            next_round_exists = VotingSession.objects.filter(
                room_id=session.room_id,
                round_number__gt=session.round_number,
            ).exists()
            if next_round_exists:
                detail = gettext("No winner was selected in this round.")
            elif session.round_number >= VotingSession.MAX_ROUNDS:
                detail = gettext("No winner was found after three voting rounds.")
            else:
                detail = gettext("No movie could be selected for this round.")
            return Response(
                {
                    "winner": None,
                    "detail": detail,
                }
            )
        return Response(
            {
                "winner": ResultSerializer(result).data,
                "detail": gettext("The voting result is ready."),
            }
        )


class CandidateViewSet(viewsets.ModelViewSet):
    queryset = Candidate.objects.select_related("session__room", "movie")
    serializer_class = CandidateSerializer
    permission_classes = (IsSessionParticipant,)

    def get_queryset(self):
        candidates = self.queryset
        if self.request.user.is_staff:
            return candidates
        return candidates.filter(
            Q(session__room__owner=self.request.user)
            | Q(session__room__members__user=self.request.user)
        ).distinct()

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [permissions.IsAdminUser()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action == "create":
            return CandidateCreateSerializer
        if self.action in ("update", "partial_update"):
            return CandidateUpdateSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        session_id = serializer.validated_data["session"].pk
        with transaction.atomic():
            session = VotingSession.objects.select_for_update().get(pk=session_id)
            if session.status != VotingSession.STATUS_ACTIVE:
                raise ValidationError(
                    gettext("Candidates can only be changed in an active session.")
                )
            candidate = serializer.save()
            transaction.on_commit(
                lambda: VotingCache.invalidate_candidates(candidate.session_id)
            )

    def perform_update(self, serializer):
        session_id = serializer.instance.session_id
        with transaction.atomic():
            session = VotingSession.objects.select_for_update().get(pk=session_id)
            if session.status != VotingSession.STATUS_ACTIVE:
                raise ValidationError(
                    gettext("Candidates can only be changed in an active session.")
                )
            candidate = serializer.save()
            transaction.on_commit(
                lambda: VotingCache.invalidate_candidates(candidate.session_id)
            )

    def perform_destroy(self, instance):
        session_id = instance.session_id
        candidate_id = instance.pk
        with transaction.atomic():
            VotingSession.objects.select_for_update().get(pk=session_id)
            user_ids = list(
                Vote.objects.filter(candidate_id=candidate_id)
                .values_list("user_id", flat=True)
                .distinct()
            )
            instance.delete()
            transaction.on_commit(
                lambda: VotingCache.clear_session(
                    session_id,
                    [candidate_id],
                    user_ids,
                )
            )


class VoteViewSet(viewsets.ModelViewSet):
    queryset = Vote.objects.select_related("candidate__session__room")
    serializer_class = VoteSerializer
    permission_classes = (CanVote,)
    http_method_names = ("get", "patch", "delete", "head", "options")

    def get_queryset(self):
        return self.queryset.filter(user=self.request.user).order_by("-created_at")

    def get_serializer_class(self):
        if self.action == "partial_update":
            return VoteUpdateSerializer
        return super().get_serializer_class()

    def get_permissions(self):
        if self.action == "list":
            return [permissions.IsAuthenticated()]
        return super().get_permissions()

    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_SECOND)
    def partial_update(self, request, *args, **kwargs):
        vote = self.get_object()
        self.check_object_permissions(request, vote)
        serializer = self.get_serializer(vote, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            updated_vote = change_vote(vote, serializer.validated_data["value"])
        except ValidationError as error:
            raise ValidationError(error.messages) from error
        return Response(VoteSerializer(updated_vote).data)

    @rate_limit(scope=SCOPE_USER, limit=5, period=PERIOD_SECOND)
    def destroy(self, request, *args, **kwargs):
        vote = self.get_object()
        self.check_object_permissions(request, vote)
        try:
            revoke_vote(vote)
        except ValidationError as error:
            raise ValidationError(error.messages) from error
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResultViewSet(viewsets.ModelViewSet):
    queryset = Result.objects.select_related("session__room", "movie")
    serializer_class = ResultSerializer
    permission_classes = (ResultReadOnly,)

    def get_queryset(self):
        results = self.queryset
        if self.request.user.is_staff:
            return results
        return results.filter(
            Q(session__room__owner=self.request.user)
            | Q(session__room__members__user=self.request.user)
        ).distinct()

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [permissions.IsAdminUser()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ResultManageSerializer
        return super().get_serializer_class()

    def destroy(self, request, *args, **kwargs):
        result = self.get_object()
        self.check_object_permissions(request, result)
        result.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
