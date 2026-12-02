from django.contrib import admin

from apps.voting.models import Candidate, Result, Vote, VotingSession


@admin.register(VotingSession)
class VotingSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "room", "round_number", "status", "started_at", "finished_at")
    list_filter = ("status", "round_number")
    search_fields = ("room__name", "room__code")


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ("session", "movie", "group_score", "position")
    search_fields = ("movie__title",)


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "candidate", "value", "voted_at")
    list_filter = ("value", "voted_at")
    search_fields = ("user__username",)


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "movie", "likes_count")
    search_fields = ("movie__title",)