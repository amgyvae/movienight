from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import (
    CASCADE,
    PROTECT,
    CharField,
    DateTimeField,
    FloatField,
    ForeignKey,
    OneToOneField,
    PositiveIntegerField,
    UniqueConstraint,
)
from django.utils import timezone
from django.utils.translation import gettext_lazy

from apps.core.models import AbstractBaseModel
from apps.core.queue import enqueue_after_commit
from apps.movies.models import Movie
from apps.rooms.models import Room


def localized_movie_title(movie: Movie, language: str) -> str:
    """Return a translated title when the catalog has one."""
    language = language.split("-")[0]
    return getattr(movie, f"title_{language}", "") or movie.title


class VotingSession(AbstractBaseModel):
    """One round of voting inside a room."""

    STATUS_MAX_LEN = 20
    STATUS_PREPARING = "preparing"
    STATUS_ACTIVE = "in_progress"
    STATUS_FINISHED = "completed"
    STATUS_CHOICES = (
        (STATUS_PREPARING, gettext_lazy("Preparing")),
        (STATUS_ACTIVE, gettext_lazy("In progress")),
        (STATUS_FINISHED, gettext_lazy("Completed")),
    )
    DURATION_MINUTES = 30
    MAX_ROUNDS = 3

    room = ForeignKey(
        to="rooms.Room",
        on_delete=CASCADE,
        related_name="voting_sessions",
        verbose_name=gettext_lazy("Room"),
    )
    round_number = PositiveIntegerField(
        default=1,
        verbose_name=gettext_lazy("Round number"),
    )
    status = CharField(
        max_length=STATUS_MAX_LEN,
        choices=STATUS_CHOICES,
        default=STATUS_PREPARING,
        verbose_name=gettext_lazy("Status"),
    )
    expires_at = DateTimeField(
        verbose_name=gettext_lazy("Expires at"),
    )
    finished_at = DateTimeField(
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Finished at"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Voting session")
        verbose_name_plural = gettext_lazy("Voting sessions")
        constraints = [
            UniqueConstraint(
                fields=("room", "round_number"),
                name="unique_room_round",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.room} #{self.round_number}"

    @classmethod
    def start(cls, room: Room) -> "VotingSession":
        """Create the next round and ask Celery to choose the candidates."""
        from apps.voting.caches import invalidate_room_card
        from apps.voting.tasks import generate_candidates

        with transaction.atomic():
            room = Room.objects.select_for_update().get(pk=room.pk)
            rounds = cls.objects.filter(room=room)
            if rounds.filter(
                status__in=(cls.STATUS_PREPARING, cls.STATUS_ACTIVE)
            ).exists():
                raise ValueError(gettext_lazy("A voting session is already active."))
            if Result.objects.filter(session__room=room).exists():
                raise ValueError(
                    gettext_lazy("A winner has already been selected for this room.")
                )
            last_round = (
                rounds.order_by("-round_number")
                .values_list("round_number", flat=True)
                .first()
                or 0
            )
            if last_round >= cls.MAX_ROUNDS:
                raise ValueError(
                    gettext_lazy("The maximum number of voting rounds was reached.")
                )
            session = cls.objects.create(
                room=room,
                round_number=last_round + 1,
                expires_at=timezone.now() + timedelta(minutes=cls.DURATION_MINUTES),
            )
            room.status = Room.STATUS_VOTING
            room.save(update_fields=("status", "updated_at"))
            transaction.on_commit(lambda: invalidate_room_card(room.pk), robust=True)
            enqueue_after_commit(generate_candidates, session.pk)
        return session

    @property
    def is_open_for_voting(self) -> bool:
        """Votes and candidates can change before the active round expires."""
        return self.status == self.STATUS_ACTIVE and self.expires_at > timezone.now()


class Candidate(AbstractBaseModel):
    """Movie that the group can vote for."""

    session = ForeignKey(
        to=VotingSession,
        on_delete=CASCADE,
        related_name="candidates",
        verbose_name=gettext_lazy("Session"),
    )
    movie = ForeignKey(
        to="movies.Movie",
        on_delete=PROTECT,
        related_name="candidates",
        verbose_name=gettext_lazy("Movie"),
    )
    group_score = FloatField(
        default=0.0,
        verbose_name=gettext_lazy("Group score"),
    )
    position = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("Position"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Candidate")
        verbose_name_plural = gettext_lazy("Candidates")
        ordering = ("position",)
        constraints = [
            UniqueConstraint(
                fields=("session", "movie"),
                name="unique_session_candidate_movie",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.movie} ({self.group_score:.2f})"


class Vote(AbstractBaseModel):
    """Like or dislike of one user for one candidate."""

    VALUE_MAX_LEN = 10
    VALUE_LIKE = "like"
    VALUE_DISLIKE = "dislike"
    VALUE_CHOICES = (
        (VALUE_LIKE, gettext_lazy("Like")),
        (VALUE_DISLIKE, gettext_lazy("Dislike")),
    )

    candidate = ForeignKey(
        to=Candidate,
        on_delete=CASCADE,
        related_name="votes",
        verbose_name=gettext_lazy("Candidate"),
    )
    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="votes",
        verbose_name=gettext_lazy("User"),
    )
    value = CharField(
        max_length=VALUE_MAX_LEN,
        choices=VALUE_CHOICES,
        verbose_name=gettext_lazy("Value"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Vote")
        verbose_name_plural = gettext_lazy("Votes")
        constraints = [
            UniqueConstraint(
                fields=("candidate", "user"),
                name="unique_candidate_user_vote",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.value} {self.candidate}"


class Result(AbstractBaseModel):
    """Winner of a finished session."""

    session = OneToOneField(
        to=VotingSession,
        on_delete=CASCADE,
        related_name="result",
        verbose_name=gettext_lazy("Session"),
    )
    movie = ForeignKey(
        to="movies.Movie",
        on_delete=PROTECT,
        related_name="results",
        verbose_name=gettext_lazy("Movie"),
    )
    likes_count = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("Likes count"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Result")
        verbose_name_plural = gettext_lazy("Results")

    def __str__(self) -> str:
        return f"{self.movie}: {self.likes_count}"
