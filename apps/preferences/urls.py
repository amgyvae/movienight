from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.preferences.views import (
    ImportJobViewSet,
    RatingViewSet,
    TasteProfileViewSet,
    WatchlistViewSet,
)

router = DefaultRouter(trailing_slash=False)
router.register("ratings", RatingViewSet, basename="rating")
router.register("watchlist", WatchlistViewSet, basename="watchlist")
router.register("imports", ImportJobViewSet, basename="import-job")
router.register("taste-profiles", TasteProfileViewSet, basename="taste-profile")
urlpatterns = [path("v1/", include(router.urls))]
