from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.movies.models import Movie
from apps.rooms.models import Room, RoomMember
from apps.users.models import User
from apps.voting.caches import VotingCache
from apps.voting.models import Candidate, Result, Vote, VotingSession
from apps.voting.ratelimit import PERIOD_SECOND, SCOPE_USER, rate_limit
from apps.voting.services.voting import cast_vote, change_vote, revoke_vote
from apps.voting.tasks import finalize_expired_sessions, finalize_session


class VoteMutationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="secret",
        )
        self.member = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="secret",
        )
        self.room = Room.objects.create(name="Test room", owner=self.owner)
        RoomMember.objects.create(room=self.room, user=self.owner)
        RoomMember.objects.create(room=self.room, user=self.member)
        movie = Movie.objects.create(
            tmdb_id=1,
            title="Movie",
            original_title="Movie",
            year=2025,
        )
        self.session = VotingSession.objects.create(
            room=self.room,
            status=VotingSession.STATUS_ACTIVE,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        self.candidate = Candidate.objects.create(
            session=self.session,
            movie=movie,
            group_score=7.5,
            position=1,
        )

    @patch("apps.voting.caches.VotingCache.ensure_tally", return_value={})
    @patch("apps.voting.caches.VotingCache.change_tally")
    @patch("apps.voting.caches.VotingCache.mark_voted")
    @patch("apps.voting.caches.VotingCache.unmark_voted")
    def test_vote_can_be_changed_and_revoked(
        self,
        unmark_voted,
        mark_voted,
        change_tally,
        ensure_tally,
    ):
        with self.captureOnCommitCallbacks(execute=True):
            vote = cast_vote(
                self.session,
                self.candidate.pk,
                self.member,
                Vote.VALUE_LIKE,
            )
            updated = change_vote(vote, Vote.VALUE_DISLIKE)
            revoke_vote(updated)

        self.assertFalse(Vote.objects.filter(pk=vote.pk).exists())
        self.assertEqual(
            [call.args[2] for call in change_tally.call_args_list],
            [1, -1],
        )
        mark_voted.assert_called_once_with(
            self.session,
            self.member.pk,
            self.candidate.pk,
        )
        unmark_voted.assert_called_once_with(
            self.session,
            self.member.pk,
            self.candidate.pk,
        )

    @patch("apps.voting.caches.VotingCache.client")
    def test_missing_tally_is_rebuilt_from_vote_rows(self, redis_client):
        vote = Vote.objects.create(
            candidate=self.candidate,
            user=self.member,
            value=Vote.VALUE_LIKE,
        )

        class FakeRedisHash:
            def __init__(self):
                self.data = {}

            def hgetall(self, key):
                return dict(self.data)

            def hset(self, key, mapping):
                self.data.update(mapping)

            def expire(self, key, seconds):
                return True

        fake_hash = FakeRedisHash()
        redis_client.return_value = fake_hash

        self.assertEqual(VotingCache.get_tally(self.session), {self.candidate.pk: 1})
        self.assertEqual(vote.value, Vote.VALUE_LIKE)


class VotingFinalizationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="secret",
        )
        self.member = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="secret",
        )
        self.room = Room.objects.create(name="Test room", owner=self.owner)
        RoomMember.objects.create(room=self.room, user=self.owner)
        RoomMember.objects.create(room=self.room, user=self.member)
        self.movies = [
            Movie.objects.create(
                tmdb_id=index,
                title=f"Movie {index}",
                original_title=f"Movie {index}",
                year=2025,
            )
            for index in (1, 2)
        ]

    def create_session(self, round_number=1):
        session = VotingSession.objects.create(
            room=self.room,
            round_number=round_number,
            status=VotingSession.STATUS_ACTIVE,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        candidates = [
            Candidate.objects.create(
                session=session,
                movie=movie,
                group_score=score,
                position=position,
            )
            for position, (movie, score) in enumerate(
                zip(self.movies, (5.0, 9.0)),
                start=1,
            )
        ]
        return session, candidates

    @patch("apps.voting.tasks.VotingCache.acquire_finalize_lock", return_value="lock")
    @patch("apps.voting.tasks.VotingCache.release_finalize_lock")
    @patch("apps.voting.tasks.VotingCache.retain_final_tally")
    @patch("apps.voting.tasks.VotingCache.clear_progress")
    @patch("apps.voting.tasks.notify_voting_result.delay")
    def test_tied_likes_choose_higher_group_score(
        self,
        notify_result,
        clear_progress,
        retain_tally,
        release_lock,
        acquire_lock,
    ):
        session, candidates = self.create_session()
        Vote.objects.create(
            candidate=candidates[0],
            user=self.owner,
            value=Vote.VALUE_LIKE,
        )
        Vote.objects.create(
            candidate=candidates[1],
            user=self.member,
            value=Vote.VALUE_LIKE,
        )

        with self.captureOnCommitCallbacks(execute=True):
            winner_id = finalize_session.run(session.pk)

        result = Result.objects.get(session=session)
        self.assertEqual(winner_id, self.movies[1].pk)
        self.assertEqual(result.movie_id, self.movies[1].pk)
        self.assertEqual(result.likes_count, 1)
        self.assertEqual(
            session.__class__.objects.get(pk=session.pk).status,
            VotingSession.STATUS_FINISHED,
        )

    @patch("apps.voting.tasks.VotingCache.acquire_finalize_lock", return_value="lock")
    @patch("apps.voting.tasks.VotingCache.release_finalize_lock")
    @patch("apps.voting.tasks.VotingCache.retain_final_tally")
    @patch("apps.voting.tasks.VotingCache.clear_progress")
    @patch("apps.voting.tasks.generate_candidates.delay")
    def test_no_likes_start_the_second_round(
        self,
        generate_candidates,
        clear_progress,
        retain_tally,
        release_lock,
        acquire_lock,
    ):
        session, _ = self.create_session()

        with self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(finalize_session.run(session.pk))

        second_round = VotingSession.objects.get(
            room=self.room,
            round_number=2,
        )
        self.assertEqual(second_round.status, VotingSession.STATUS_PREPARING)
        generate_candidates.assert_called_once_with(second_round.pk)

    @patch("apps.voting.tasks.VotingCache.acquire_finalize_lock", return_value="lock")
    @patch("apps.voting.tasks.VotingCache.release_finalize_lock")
    @patch("apps.voting.tasks.VotingCache.retain_final_tally")
    @patch("apps.voting.tasks.VotingCache.clear_progress")
    @patch("apps.voting.tasks.notify_voting_result.delay")
    def test_third_empty_round_finishes_without_a_result(
        self,
        notify_result,
        clear_progress,
        retain_tally,
        release_lock,
        acquire_lock,
    ):
        session, _ = self.create_session(round_number=3)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(finalize_session.run(session.pk))

        session.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(session.status, VotingSession.STATUS_FINISHED)
        self.assertEqual(self.room.status, Room.STATUS_FINISHED)
        self.assertFalse(Result.objects.filter(session=session).exists())
        self.assertFalse(
            VotingSession.objects.filter(
                room=self.room,
                round_number__gt=VotingSession.MAX_ROUNDS,
            ).exists()
        )
        notify_result.assert_called_once_with(session.pk)

    @patch(
        "apps.voting.tasks.VotingCache.acquire_finalize_lock",
        side_effect=("lock", None),
    )
    @patch("apps.voting.tasks.VotingCache.release_finalize_lock")
    @patch("apps.voting.tasks.VotingCache.retain_final_tally")
    @patch("apps.voting.tasks.VotingCache.clear_progress")
    @patch("apps.voting.tasks.notify_voting_result.delay")
    def test_finalize_lock_prevents_duplicate_completion(
        self,
        notify_result,
        clear_progress,
        retain_tally,
        release_lock,
        acquire_lock,
    ):
        session, candidates = self.create_session()
        Vote.objects.create(
            candidate=candidates[0],
            user=self.owner,
            value=Vote.VALUE_LIKE,
        )

        with self.captureOnCommitCallbacks(execute=True):
            finalize_session.run(session.pk)
            self.assertIsNone(finalize_session.run(session.pk))

        self.assertEqual(Result.objects.filter(session=session).count(), 1)
        self.assertEqual(acquire_lock.call_count, 2)

    @patch("apps.voting.tasks.finalize_session.delay")
    def test_expiry_sweeper_only_schedules_expired_active_sessions(self, finalize):
        expired_session, _ = self.create_session()
        expired_session.expires_at = timezone.now() - timedelta(seconds=1)
        expired_session.save(update_fields=("expires_at",))
        future_session = VotingSession.objects.create(
            room=self.room,
            round_number=2,
            status=VotingSession.STATUS_ACTIVE,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        self.assertEqual(finalize_expired_sessions.run(), 1)
        finalize.assert_called_once_with(expired_session.pk)
        self.assertNotEqual(expired_session.pk, future_session.pk)


class VotingApiAccessTests(TestCase):
    def test_non_member_cannot_access_another_rooms_session(self):
        owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="secret",
        )
        stranger = User.objects.create_user(
            username="stranger",
            email="stranger@example.com",
            password="secret",
        )
        room = Room.objects.create(name="Private room", owner=owner)
        session = VotingSession.objects.create(
            room=room,
            status=VotingSession.STATUS_ACTIVE,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        client = APIClient()
        client.force_authenticate(stranger)

        response = client.get(f"/api/voting/sessions/{session.pk}/next/")

        self.assertEqual(response.status_code, 404)


class VotingRateLimitTests(SimpleTestCase):
    def test_sixth_vote_request_in_a_second_returns_429(self):
        request = RequestFactory().post("/")
        request.user = SimpleNamespace(is_authenticated=True, pk=7)
        view = rate_limit(
            scope=SCOPE_USER,
            limit=5,
            period=PERIOD_SECOND,
        )(lambda self, request: Response(status=200))

        with patch("apps.voting.ratelimit.VotingCache.client") as client:
            client.return_value.eval.side_effect = (1, 2, 3, 4, 5, 6)
            responses = [view(None, request) for _ in range(6)]

        self.assertEqual(
            [response.status_code for response in responses], [200] * 5 + [429]
        )
