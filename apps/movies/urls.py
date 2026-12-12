from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.movies.views import (
    GenreViewSet,
    MovieCreditViewSet,
    MovieViewSet,
    PersonViewSet,
)

router = DefaultRouter(trailing_slash=False)
router.register(prefix="genres", viewset=GenreViewSet, basename="genre")
router.register(prefix="people", viewset=PersonViewSet, basename="person")
router.register(prefix="movies", viewset=MovieViewSet, basename="movie")
router.register(prefix="credits", viewset=MovieCreditViewSet, basename="credit")

urlpatterns = [
    path("v1/", include(router.urls)),
]
