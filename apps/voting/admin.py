from django.contrib.admin import ModelAdmin, TabularInline, action, display, register
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy

from apps.core.admin_utils import status_label
from apps.voting.models import Candidate, Result, Vote, VotingSession


class CandidateInline(TabularInline):
    """Candidates shown inside the session page."""

    model = Candidate
    extra = 0
    fields = (
        "position",
        "movie",
        "group_score",
    )
    readonly_fields = ("group_score",)


@register(VotingSession)
class VotingSessionAdmin(ModelAdmin):
    """VotingSession model admin configuration class."""

    list_display = (
        "id",
        "room",
        "round_number",
        "status_label",
        "expires_at",
        "finished_at",
    )
    list_filter = ("status",)
    search_fields = ("room__name",)
    list_select_related = ("room",)
    inlines = (CandidateInline,)
    actions = ("expire_sessions",)

    @display(description=gettext_lazy("Status"), ordering="status")
    def status_label(self, obj: VotingSession) -> SafeString:
        """Colored status of the session."""
        return status_label(obj.status, obj.get_status_display())

    @action(description=gettext_lazy("Mark selected active sessions as expired"))
    def expire_sessions(
        self, request: HttpRequest, queryset: QuerySet[VotingSession]
    ) -> None:
        """Move the deadline to now, the periodic task finishes these sessions."""
        count: int = queryset.filter(status=VotingSession.STATUS_ACTIVE).update(
            expires_at=timezone.now()
        )
        self.message_user(
            request, gettext_lazy("Sessions expired: %(count)s") % {"count": count}
        )


@register(Candidate)
class CandidateAdmin(ModelAdmin):
    """Candidate model admin configuration class."""

    list_display = (
        "id",
        "session",
        "movie",
        "group_score",
        "position",
    )
    search_fields = ("movie__title",)
    list_select_related = (
        "session",
        "movie",
    )


@register(Vote)
class VoteAdmin(ModelAdmin):
    """Vote model admin configuration class."""

    list_display = (
        "id",
        "user",
        "candidate",
        "value",
        "created_at",
    )
    list_filter = ("value",)
    list_select_related = (
        "user",
        "candidate",
    )


@register(Result)
class ResultAdmin(ModelAdmin):
    """Result model admin configuration class."""

    list_display = (
        "id",
        "session",
        "movie",
        "likes_count",
        "created_at",
    )
    list_select_related = (
        "session",
        "movie",
    )
