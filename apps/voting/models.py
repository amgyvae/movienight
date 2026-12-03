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
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeSampedModel


class VotingSession(TimeSampedModel):
    STATUS_PREPARING = "preparing"
    STATUS_ACTIVE = "in_progress"
    STATUS_FINISHED = "completed"
    STATUS_CHOICES = (
        (STATUS_PREPARING, _("Preparing")),
        (STATUS_ACTIVE, _("In progress")),
        (STATUS_FINISHED, _("Completed")),
    )
    DURATION_MINUTES = 30
    MAX_ROUNDS = 3

    room = ForeignKey(
        "rooms.Room",
        on_delete=CASCADE,
        related_name="voting_sessions",
        verbose_name=_("Room"),
    )
    round_number = PositiveIntegerField(default=1, verbose_name=_("Round number"))
    status = CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PREPARING,
        verbose_name=_("Status"),
    )
    expires_at = DateTimeField(verbose_name=_("Expires at"))
    finished_at = DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Finished at"),
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = [  # noqa: RUF012
            UniqueConstraint(
                fields=("room", "round_number"),
                name="unique_room_round",
            ),
        ]
        verbose_name = _("Voting session")
        verbose_name_plural = _("Voting sessions")

    def __str__(self):
        return f"{self.room} #{self.round_number}"

    @classmethod
    def start(cls, room):
        from apps.voting.tasks import generate_candidates

        with transaction.atomic():
            room = room.__class__.objects.select_for_update().get(pk=room.pk)
            last_round = (
                cls.objects.filter(room=room)
                .order_by("-round_number")
                .values_list("round_number", flat=True)
                .first()
                or 0
            )
            if last_round >= cls.MAX_ROUNDS:
                raise ValueError(_("The maximum number of voting rounds was reached."))
            if cls.objects.filter(
                room=room,
                status__in=(cls.STATUS_PREPARING, cls.STATUS_ACTIVE),
            ).exists():
                raise ValueError(_("A voting session is already active."))
            if Result.objects.filter(session__room=room).exists():
                raise ValueError(_("A winner has already been selected for this room."))

            session = cls.objects.create(
                room=room,
                round_number=last_round + 1,
                expires_at=timezone.now() + timedelta(minutes=cls.DURATION_MINUTES),
            )
            room.status = room.STATUS_VOTING
            room.save(update_fields=("status", "updated_at"))
            transaction.on_commit(lambda: generate_candidates.delay(session.pk))
        return session


class Candidate(TimeSampedModel):
    session = ForeignKey(
        VotingSession,
        on_delete=CASCADE,
        related_name="candidates",
        verbose_name=_("Session"),
    )
    movie = ForeignKey(
        "movies.Movie",
        on_delete=PROTECT,
        related_name="candidates",
        verbose_name=_("Movie"),
    )
    group_score = FloatField(default=0.0, verbose_name=_("Group score"))
    position = PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ("position",)
        constraints = [  # noqa: RUF012
            UniqueConstraint(
                fields=("session", "movie"),
                name="unique_session_candidate_movie",
            ),
        ]
        verbose_name = _("Candidate")
        verbose_name_plural = _("Candidates")

    def __str__(self):
        return f"{self.movie} ({self.group_score:.2f})"


class Vote(TimeSampedModel):
    VALUE_LIKE = "like"
    VALUE_DISLIKE = "dislike"
    VALUE_CHOICES = (
        (VALUE_LIKE, _("Like")),
        (VALUE_DISLIKE, _("Dislike")),
    )

    candidate = ForeignKey(
        Candidate,
        on_delete=CASCADE,
        related_name="votes",
        verbose_name=_("Candidate"),
    )
    user = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="votes",
        verbose_name=_("User"),
    )
    value = CharField(max_length=10, choices=VALUE_CHOICES, verbose_name=_("Value"))

    class Meta:
        constraints = [  # noqa: RUF012
            UniqueConstraint(
                fields=("candidate", "user"),
                name="unique_candidate_user_vote",
            ),
        ]
        verbose_name = _("Vote")
        verbose_name_plural = _("Votes")

    def __str__(self):
        return f"{self.user} {self.value} {self.candidate}"


class Result(TimeSampedModel):
    session = OneToOneField(
        VotingSession,
        on_delete=CASCADE,
        related_name="result",
        verbose_name=_("Session"),
    )
    movie = ForeignKey(
        "movies.Movie",
        on_delete=PROTECT,
        related_name="results",
        verbose_name=_("Movie"),
    )
    likes_count = PositiveIntegerField(default=0, verbose_name=_("Likes count"))

    class Meta:
        verbose_name = _("Result")
        verbose_name_plural = _("Results")

    def __str__(self):
        return f"{self.movie}: {self.likes_count}"
