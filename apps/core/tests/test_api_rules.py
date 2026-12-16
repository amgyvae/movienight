"""Rules every endpoint must follow: no 500, filters are validated, no N+1."""

from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_400_BAD_REQUEST,
    HTTP_503_SERVICE_UNAVAILABLE,
)
from rest_framework.test import APIClient

from apps.movies.models import Genre, Movie, MovieCredit, Person
from apps.rooms.models import Room, RoomMember
from apps.users.caches import OneTimePasswordCacheAccessor
from apps.users.models import User

MOVIES_URL = "/api/movies/v1/movies"
ROOMS_URL = "/api/rooms/v1/rooms"
TASK_DELAY = "apps.users.views.{}.delay"
HUGE_NUMBER = "9" * 40
MAX_DETAIL_QUERIES = 8
CREDITS_COUNT = 8
MEMBERS_COUNT = 5


class ApiRulesTests(TestCase):
    """Smoke tests of the common API rules."""

    def setUp(self) -> None:
        """Create a user, a genre and two movies."""
        self.user = User.objects.create_user(
            username="owner", email="owner@test.com", password="Movie12345!"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.genre = Genre.objects.create(tmdb_id=1, name="Drama")
        self.movie = Movie.objects.create(title="Alpha", tmdb_id=1, year=2000)
        self.movie.genres.add(self.genre)
        Movie.objects.create(title="Beta", tmdb_id=2, year=2001)

    def test_bad_ids_answer_400(self) -> None:
        """Unicode digits, text and huge numbers are 400, never 500."""
        for pk in ("%C2%B2", "abc", HUGE_NUMBER):
            response = self.client.get(f"{MOVIES_URL}/{pk}")
            self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_movie_filters(self) -> None:
        """Valid filters narrow the list, invalid ones answer 400."""

        def count(query: str) -> int:
            return self.client.get(f"{MOVIES_URL}{query}").data["count"]

        self.assertEqual(count(""), 2)
        self.assertEqual(count("?search=alp"), 1)
        self.assertEqual(count(f"?genre={self.genre.id}"), 1)
        self.assertEqual(count("?year=2001"), 1)
        for query in ("?year=abc", f"?genre={HUGE_NUMBER}"):
            response = self.client.get(f"{MOVIES_URL}{query}")
            self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_preferences_filters_are_validated(self) -> None:
        """Wrong choices and booleans are rejected."""
        for url in (
            "/api/preferences/v1/ratings?source=unknown",
            "/api/preferences/v1/watchlist?is_watched=maybe",
            "/api/preferences/v1/imports?status=unknown",
            "/api/voting/v1/votes?session=abc",
        ):
            self.assertEqual(self.client.get(url).status_code, HTTP_400_BAD_REQUEST)
        response = self.client.get("/api/preferences/v1/watchlist?is_watched=false")
        self.assertEqual(response.status_code, HTTP_200_OK)

    def test_movie_detail_has_no_n_plus_one(self) -> None:
        """The credits and their people are loaded with a few queries."""
        for index in range(CREDITS_COUNT):
            person = Person.objects.create(name=f"P{index}", tmdb_id=100 + index)
            MovieCredit.objects.create(
                movie=self.movie, person=person, role="actor", order=index
            )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"{MOVIES_URL}/{self.movie.id}")
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertLessEqual(len(queries), MAX_DETAIL_QUERIES)

    def test_room_detail_has_no_n_plus_one(self) -> None:
        """The members and their users are loaded with a few queries."""
        room = Room.objects.create(name="Room", owner=self.user)
        RoomMember.objects.create(room=room, user=self.user)
        for index in range(MEMBERS_COUNT):
            member = User.objects.create_user(
                username=f"u{index}", email=f"u{index}@test.com", password="Movie12345!"
            )
            RoomMember.objects.create(room=room, user=member)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"{ROOMS_URL}/{room.id}")
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertLessEqual(len(queries), MAX_DETAIL_QUERIES)


class QueueFailureTests(TestCase):
    """A broken Celery broker must never leave data behind a 500 answer."""

    def setUp(self) -> None:
        """Create a user that is logged in."""
        self.user = User.objects.create_user(
            username="owner", email="owner@test.com", password="Movie12345!"
        )
        self.client = APIClient()

    def test_register_survives_a_broken_queue(self) -> None:
        """The user is saved and the answer is 201, not 500."""
        with (
            patch(TASK_DELAY.format("send_verification_email"), side_effect=OSError),
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                "/api/users/v1/users/register",
                {
                    "email": "new@test.com",
                    "username": "new",
                    "password": "Movie12345!",
                },
                format="json",
            )
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(email="new@test.com").exists())

    def test_verification_code_answers_503_and_forgets_the_code(self) -> None:
        """The code is not kept when the email could not be queued."""
        self.client.force_authenticate(self.user)
        with patch(TASK_DELAY.format("send_verification_email"), side_effect=OSError):
            response = self.client.post("/api/users/v1/users/verify-email/send")
        self.assertEqual(response.status_code, HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIsNone(OneTimePasswordCacheAccessor.get(self.user.id))
