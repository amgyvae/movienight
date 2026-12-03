from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.voting.views import (
    CandidateViewSet,
    ResultViewSet,
    VoteViewSet,
    VotingSessionViewSet,
)

router = DefaultRouter(trailing_slash=False)
router.trailing_slash = "/?"
router.register(prefix="sessions", viewset=VotingSessionViewSet, basename="session")
router.register(prefix="candidates", viewset=CandidateViewSet, basename="candidate")
router.register(prefix="votes", viewset=VoteViewSet, basename="vote")
router.register(prefix="results", viewset=ResultViewSet, basename="result")

urlpatterns = [
    path("v1/", include(router.urls)),
    path("", include((router.urls, "voting"), namespace="voting-legacy")),
]
