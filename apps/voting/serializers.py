from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.rooms.models import Room
from apps.voting.models import Candidate, Result, Vote, VotingSession


def _movie_data(movie):
    language = (get_language() or "en").split("-")[0]
    title = getattr(movie, f"title_{language}", "") if language in ("ru", "kk") else ""
    return {
        "id": movie.pk,
        "title": title or movie.title,
        "year": movie.year,
    }


class VotingSessionSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = VotingSession
        fields = (
            "id",
            "room",
            "round_number",
            "status",
            "status_label",
            "expires_at",
            "finished_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class VotingSessionCreateSerializer(serializers.ModelSerializer):
    room = serializers.PrimaryKeyRelatedField(queryset=Room.objects.all())

    class Meta:
        model = VotingSession
        fields = ("room",)

    def validate_room(self, room):
        if VotingSession.objects.filter(
            room=room,
            status__in=(VotingSession.STATUS_PREPARING, VotingSession.STATUS_ACTIVE),
        ).exists():
            raise serializers.ValidationError(_("A voting session is already active."))
        if Result.objects.filter(session__room=room).exists():
            raise serializers.ValidationError(
                _("A winner has already been selected for this room.")
            )
        last_round = (
            VotingSession.objects.filter(room=room)
            .order_by("-round_number")
            .values_list("round_number", flat=True)
            .first()
            or 0
        )
        if last_round >= VotingSession.MAX_ROUNDS:
            raise serializers.ValidationError(
                _("The maximum number of voting rounds was reached.")
            )
        return room

    def create(self, validated_data):
        try:
            return VotingSession.start(validated_data["room"])
        except ValueError as error:
            raise serializers.ValidationError({"room": str(error)}) from error


class CandidateSerializer(serializers.ModelSerializer):
    movie_data = serializers.SerializerMethodField()

    class Meta:
        model = Candidate
        fields = (
            "id",
            "session",
            "movie",
            "movie_data",
            "group_score",
            "position",
            "created_at",
        )
        read_only_fields = ("id", "movie_data", "created_at")

    def get_movie_data(self, candidate):
        return _movie_data(candidate.movie)


class CandidateCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Candidate
        fields = ("session", "movie", "group_score", "position")
        extra_kwargs = {  # noqa: RUF012
            "group_score": {"required": False},
            "position": {"required": False},
        }

    def validate(self, attrs):
        session = attrs["session"]
        if session.status != VotingSession.STATUS_ACTIVE:
            raise serializers.ValidationError(
                {"session": _("Candidates can only be changed in an active session.")}
            )
        if session.candidates.filter(movie=attrs["movie"]).exists():
            raise serializers.ValidationError(
                {"movie": _("This movie is already a candidate.")}
            )
        if "position" not in attrs:
            attrs["position"] = session.candidates.count() + 1
        return attrs


class CandidateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Candidate
        fields = ("movie", "group_score", "position")

    def validate_movie(self, movie):
        candidate = self.instance
        if (
            candidate.session.candidates.filter(movie=movie)
            .exclude(pk=candidate.pk)
            .exists()
        ):
            raise serializers.ValidationError(_("This movie is already a candidate."))
        return movie


class VoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vote
        fields = ("id", "candidate", "value", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        candidate = attrs["candidate"]
        session = candidate.session
        user = self.context["request"].user
        if session.status != VotingSession.STATUS_ACTIVE:
            raise serializers.ValidationError(_("The voting session is not active."))
        if not session.room.members.filter(user=user).exists():
            raise serializers.ValidationError(_("You are not a member of this room."))
        if Vote.objects.filter(candidate=candidate, user=user).exists():
            raise serializers.ValidationError(
                _("You have already voted for this movie.")
            )
        return attrs


class VoteUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vote
        fields = ("value",)


class ResultSerializer(serializers.ModelSerializer):
    movie_data = serializers.SerializerMethodField()

    class Meta:
        model = Result
        fields = ("id", "session", "movie", "movie_data", "likes_count", "created_at")
        read_only_fields = fields

    def get_movie_data(self, result):
        return _movie_data(result.movie)


class ResultManageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Result
        fields = ("session", "movie", "likes_count")

    def validate_session(self, session):
        if session.status != VotingSession.STATUS_FINISHED:
            raise serializers.ValidationError(_("Results require a finished session."))
        return session
