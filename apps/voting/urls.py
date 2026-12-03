from rest_framework.routers import DefaultRouter

from apps.voting.api_views import (
    CandidateViewSet,
    ResultViewSet,
    VoteViewSet,
    VotingSessionViewSet,
)

router = DefaultRouter()
router.register("sessions", VotingSessionViewSet, basename="voting-session")
router.register("candidates", CandidateViewSet, basename="voting-candidate")
router.register("votes", VoteViewSet, basename="voting-vote")
router.register("results", ResultViewSet, basename="voting-result")

urlpatterns = router.urls
