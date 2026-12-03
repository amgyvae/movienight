import tempfile
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import translation
from rest_framework.test import APIClient, APIRequestFactory

from apps.movies.models import Genre, Movie, MovieCredit, Person
from apps.preferences.caches import (
    acquire_import_lock,
    lock_key,
    profile_key,
    progress_key,
    refresh_import_lock,
    release_import_lock,
)
from apps.preferences.models import ImportJob, TasteProfile, UnmatchedEntry, UserRating
from apps.preferences.permissions import (
    ImportJobEditable,
    IsAdminOrSystemWrite,
    IsOwner,
)
from apps.preferences.tasks import (
    process_import_job,
    recalculate_taste_profile,
    retry_unmatched_entries,
)

BASE = "/api/preferences/v1/"
CSV = "Date,Name,Year,Rating\n2026-12-01,Arrival,2016,4.5\n"


def upload(content=CSV, name="ratings.csv"):
    return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")


class CachePipeline:
    """Test adapter for the branch's Redis rate-limit pipeline."""

    def incr(self, key):
        self.key = key

    def expire(self, key, seconds):
        self.timeout = seconds

    def execute(self):
        cache.add(self.key, 0, timeout=self.timeout)
        return [cache.incr(self.key), True]


class CacheRedis:
    def pipeline(self):
        return CachePipeline()


class PreferencesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.tempdir.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.user = get_user_model().objects.create_user(
            "one@test.com", "one", "Password123!"
        )
        self.other = get_user_model().objects.create_user(
            "two@test.com", "two", "Password123!"
        )
        self.movie = Movie.objects.create(
            tmdb_id=329865, title="Arrival", original_title="Arrival", year=2016
        )
        self.genre = Genre.objects.create(tmdb_id=1, name="Science Fiction")
        self.movie.genres.add(self.genre)
        self.person = Person.objects.create(
            tmdb_id=2, name="Denis Villeneuve", known_for="director"
        )
        MovieCredit.objects.create(
            movie=self.movie, person=self.person, role="director"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        for target, kwargs in (
            ("apps.core.ratelimit.redis_client", {"return_value": CacheRedis()}),
            ("apps.preferences.views.acquire_import_lock", {"return_value": "token"}),
            ("apps.preferences.views.release_import_lock", {}),
            ("apps.preferences.tasks.acquire_import_lock", {"return_value": "token"}),
            ("apps.preferences.tasks.refresh_import_lock", {"return_value": True}),
            ("apps.preferences.tasks.release_import_lock", {}),
            ("apps.preferences.tasks.recalculate_taste_profile.delay", {}),
            ("apps.preferences.views.process_import_job.delay", {}),
        ):
            mock = patch(target, **kwargs)
            mock.start()
            self.addCleanup(mock.stop)

    def job(self, content=CSV, **kwargs):
        return ImportJob.objects.create(
            user=kwargs.pop("user", self.user), file=upload(content), **kwargs
        )

    def run_import(self, job):
        process_import_job(job.pk, lock_token="token")
        job.refresh_from_db()
        return job

    def test_authentication_required(self):
        self.client.force_authenticate(None)
        for endpoint in ("ratings", "watchlist", "imports", "taste-profiles"):
            self.assertEqual(self.client.get(BASE + endpoint).status_code, 401)

    def test_import_create_enqueues_owned_job(self):
        response = self.client.post(
            BASE + "imports", {"file": upload()}, format="multipart"
        )
        self.assertEqual(response.status_code, 201)
        job = ImportJob.objects.get(pk=response.data["id"])
        self.assertEqual(job.user, self.user)
        self.assertNotIn("file", response.data)
        from apps.preferences.views import process_import_job as task

        task.delay.assert_called_once_with(job.pk, lock_token="token")

    def test_create_rejects_concurrent_import_and_releases_lease(self):
        self.job()
        response = self.client.post(
            BASE + "imports", {"file": upload()}, format="multipart"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(ImportJob.objects.count(), 1)
        from apps.preferences.views import release_import_lock as release

        release.assert_called_once_with(self.user.pk, "token")

    def test_redis_lease_prevents_second_import(self):
        with patch("apps.preferences.views.acquire_import_lock", return_value=None):
            response = self.client.post(
                BASE + "imports", {"file": upload()}, format="multipart"
            )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(ImportJob.objects.exists())

    def test_queue_failure_marks_job_failed(self):
        with patch(
            "apps.preferences.views.process_import_job.delay", side_effect=RuntimeError
        ):
            response = self.client.post(
                BASE + "imports", {"file": upload()}, format="multipart"
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(ImportJob.objects.get().status, ImportJob.STATUS_FAILED)

    def test_upload_validation(self):
        for payload in (
            {"file": upload(name="file.zip")},
            {"file": upload(), "source": "manual"},
            {"file": upload("x" * (5 * 1024 * 1024 + 1))},
        ):
            self.assertEqual(
                self.client.post(
                    BASE + "imports", payload, format="multipart"
                ).status_code,
                400,
            )

    def test_other_users_cannot_access_jobs_or_actions(self):
        job = self.job(user=self.other)
        for endpoint, method in (
            ("", "get"),
            ("/progress", "get"),
            ("/unmatched", "get"),
            ("/retry", "post"),
            ("/cancel", "post"),
        ):
            response = getattr(self.client, method)(f"{BASE}imports/{job.pk}{endpoint}")
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(BASE + "imports").data["count"], 0)

    def test_progress_falls_back_to_database(self):
        job = self.job(status="completed", total=3, matched=2, failed=1)
        response = self.client.get(f"{BASE}imports/{job.pk}/progress")
        self.assertEqual(response.data["processed"], 3)
        self.assertEqual(cache.get(progress_key(job.pk))["matched"], 2)

    def test_progress_replaces_stale_counters_with_same_status(self):
        job = self.job(status="completed", total=3, matched=2, failed=1)
        cache.set(progress_key(job.pk), {"status": "completed", "matched": 0})
        response = self.client.get(f"{BASE}imports/{job.pk}/progress")
        self.assertEqual(response.data["matched"], 2)

    def test_retry_only_failed_or_cancelled(self):
        for state in ("pending", "processing", "completed"):
            job = self.job(status=state)
            self.assertEqual(
                self.client.post(f"{BASE}imports/{job.pk}/retry").status_code, 403
            )
            job.delete()
        for state in ("failed", "cancelled"):
            cache.clear()
            job = self.job(status=state)
            response = self.client.post(f"{BASE}imports/{job.pk}/retry")
            self.assertEqual(response.status_code, 202)
            job.refresh_from_db()
            self.assertEqual(job.status, "pending")
            job.delete()

    def test_cancel_and_worker_respects_cancelled_status(self):
        job = self.job()
        self.assertEqual(
            self.client.post(f"{BASE}imports/{job.pk}/cancel").status_code, 200
        )
        self.run_import(job)
        self.assertEqual(job.status, "cancelled")
        self.assertFalse(UserRating.objects.exists())

    def test_import_processes_utf8_bom_normalizes_and_updates_progress(self):
        job = self.job("\ufeff" + CSV)
        self.run_import(job)
        rating = UserRating.objects.get()
        self.assertEqual(rating.normalized_rating, 9)
        self.assertEqual(rating.watched_at, date(2026, 12, 1))
        self.assertEqual(
            (job.status, job.total, job.matched, job.failed), ("completed", 1, 1, 0)
        )
        self.assertEqual(cache.get(progress_key(job.pk))["processed"], 1)

    def test_missing_ambiguous_and_invalid_rows_have_reasons(self):
        Movie.objects.create(
            tmdb_id=99, title="Arrival", original_title="Arrival", year=2016
        )
        content = "Name,Year,Rating\nMissing,2000,3\nArrival,2016,4\nBad,no,nan\n"
        job = self.run_import(self.job(content))
        self.assertEqual((job.matched, job.failed), (0, 3))
        self.assertEqual(
            set(job.unmatched_entries.values_list("reason", flat=True)),
            {"not_found", "ambiguous", "invalid_row"},
        )

    def test_nonfinite_out_of_range_and_fractional_stars_are_invalid(self):
        content = "Name,Year,Rating\n" + "".join(
            f"Arrival,2016,{raw}\n" for raw in ("nan", "inf", "6", "-1", "3.3")
        )
        job = self.run_import(self.job(content))
        self.assertEqual(job.failed, 5)
        self.assertFalse(UserRating.objects.exists())

    def test_bad_csv_and_encoding_fail_and_release_lock(self):
        for content in ("wrong,columns\n1,2\n", "Name,Year,Rating\n" + "a" * 200000):
            job = self.run_import(self.job(content))
            self.assertEqual(job.status, "failed")
        from apps.preferences.tasks import release_import_lock as release

        self.assertEqual(release.call_count, 2)

    def test_repeat_delivery_does_not_duplicate_ratings(self):
        job = self.run_import(self.job())
        process_import_job(job.pk, lock_token="token")
        self.assertEqual(UserRating.objects.count(), 1)

    def test_invalid_utf8_marks_import_failed(self):
        job = ImportJob.objects.create(
            user=self.user,
            file=SimpleUploadedFile("ratings.csv", b"Name,Year,Rating\n\xff,2000,4"),
        )
        with self.assertLogs("apps.preferences.tasks", level="ERROR"):
            self.run_import(job)
        self.assertEqual(job.status, "failed")

    def test_lost_lease_stops_processing(self):
        job = self.job()
        with (
            patch(
                "apps.preferences.tasks.refresh_import_lock", side_effect=[True, False]
            ),
            self.assertLogs("apps.preferences.tasks", level="ERROR"),
        ):
            self.run_import(job)
        self.assertEqual(job.status, "failed")
        self.assertFalse(UserRating.objects.exists())

    def test_retry_does_not_duplicate_rows_or_unmatched_entries(self):
        job = self.run_import(self.job(CSV + "2026-12-02,Missing,2000,3\n"))
        job.status = "failed"
        job.save()
        response = self.client.post(f"{BASE}imports/{job.pk}/retry")
        self.assertEqual(response.status_code, 202)
        self.run_import(job)
        self.assertEqual(UserRating.objects.count(), 1)
        self.assertEqual(job.unmatched_entries.count(), 1)
        self.assertEqual((job.total, job.matched, job.failed), (2, 1, 1))

    def test_duplicate_processing_delivery_does_not_release_worker_lease(self):
        job = self.job(status="processing")
        process_import_job(job.pk, lock_token="token")
        from apps.preferences.tasks import release_import_lock as release

        release.assert_not_called()

    def test_worker_observes_cancellation_between_rows(self):
        job = self.job(CSV + "2026-12-02,Missing,2000,3\n")
        from apps.preferences.caches import publish_progress

        def cancel_after_first(current):
            result = publish_progress(current)
            if current.matched == 1:
                ImportJob.objects.filter(pk=job.pk).update(status="cancelled")
            return result

        with patch(
            "apps.preferences.tasks.publish_progress", side_effect=cancel_after_first
        ):
            self.run_import(job)
        self.assertEqual((job.status, job.matched, job.failed), ("cancelled", 1, 0))

    def test_manual_rating_is_not_overwritten(self):
        UserRating.objects.create(
            user=self.user,
            movie=self.movie,
            raw_rating=6,
            normalized_rating=6,
            source="manual",
        )
        self.run_import(self.job())
        self.assertEqual(UserRating.objects.get().normalized_rating, 6)

    def test_periodic_retry_preserves_metadata_and_is_idempotent(self):
        job = self.run_import(
            self.job(
                "Name,Year,Rating,Watched Date,Review\n"
                "New Film,2025,4,2026-12-01,Great\n"
            )
        )
        movie = Movie.objects.create(
            tmdb_id=42, title="New Film", original_title="New Film", year=2025
        )
        self.assertEqual(retry_unmatched_entries(), 1)
        self.assertEqual(retry_unmatched_entries(), 0)
        entry = job.unmatched_entries.get()
        self.assertEqual(entry.resolved_movie, movie)
        rating = UserRating.objects.get()
        self.assertEqual(
            (rating.review, rating.watched_at), ("Great", date(2026, 12, 1))
        )
        job.refresh_from_db()
        self.assertEqual((job.total, job.matched, job.failed), (1, 1, 0))

    def test_periodic_retry_skips_active_and_cancelled_jobs(self):
        job = self.job(status="cancelled", total=1, failed=1)
        UnmatchedEntry.objects.create(job=job, title="Arrival", year=2016, raw_rating=4)
        self.assertEqual(retry_unmatched_entries(), 0)
        job.status = "completed"
        job.save()
        self.job()
        self.assertEqual(retry_unmatched_entries(), 0)

    def test_profile_recalculation_averages_genres_and_people(self):
        UserRating.objects.create(
            user=self.user, movie=self.movie, raw_rating=9, normalized_rating=9
        )
        cache.set(profile_key(self.user.pk), ["stale"])
        self.assertEqual(recalculate_taste_profile(self.user.pk), 2)
        self.assertEqual(TasteProfile.objects.filter(user=self.user).count(), 2)
        for profile in TasteProfile.objects.all():
            self.assertAlmostEqual(profile.weight, 0.8)
        self.assertIsNone(cache.get(profile_key(self.user.pk)))
        recalculate_taste_profile(self.user.pk)
        self.assertEqual(TasteProfile.objects.count(), 2)
        UserRating.objects.all().delete()
        recalculate_taste_profile(self.user.pk)
        self.assertFalse(TasteProfile.objects.exists())

    def test_rating_api_normalizes_rejects_duplicates_and_hides_other_users(self):
        response = self.client.post(
            BASE + "ratings",
            {"movie": self.movie.pk, "raw_rating": 4, "source": "letterboxd"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["normalized_rating"], 8)
        self.assertEqual(
            self.client.post(
                BASE + "ratings", {"movie": self.movie.pk, "raw_rating": 2}
            ).status_code,
            400,
        )
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(BASE + "ratings").data["count"], 0)
        self.assertEqual(
            self.client.patch(
                f"{BASE}ratings/{response.data['id']}", {"raw_rating": 1}
            ).status_code,
            404,
        )

    def test_rating_validation(self):
        for raw in (11, -1, "nan", "inf"):
            response = self.client.post(
                BASE + "ratings", {"movie": self.movie.pk, "raw_rating": raw}
            )
            self.assertEqual(response.status_code, 400)

    def test_stats_only_count_current_user(self):
        UserRating.objects.create(
            user=self.other, movie=self.movie, raw_rating=9, normalized_rating=9
        )
        self.assertEqual(self.client.get(BASE + "ratings/stats").data["count"], 0)

    def test_watchlist_duplicate_rejected(self):
        payload = {"movie": self.movie.pk}
        self.assertEqual(self.client.post(BASE + "watchlist", payload).status_code, 201)
        self.assertEqual(self.client.post(BASE + "watchlist", payload).status_code, 400)

    def test_profile_cached_and_regular_user_cannot_write(self):
        TasteProfile.objects.create(user=self.user, genre=self.genre, weight=0.5)
        TasteProfile.objects.create(user=self.other, genre=self.genre, weight=-0.5)
        response = self.client.get(BASE + "taste-profiles")
        self.assertEqual(len(response.data), 1)
        self.assertIsNotNone(cache.get(profile_key(self.user.pk)))
        self.assertEqual(
            self.client.post(
                BASE + "taste-profiles", {"genre": self.genre.pk, "weight": 1}
            ).status_code,
            403,
        )

    def test_staff_profile_writes_invalidate_cache_and_validate_target(self):
        self.user.is_staff = True
        self.user.save()
        self.client.get(BASE + "taste-profiles")
        response = self.client.post(
            BASE + "taste-profiles", {"genre": self.genre.pk, "weight": 0.5}
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(cache.get(profile_key(self.user.pk)))
        for payload in (
            {"genre": self.genre.pk, "person": self.person.pk, "weight": 0},
            {"weight": 0},
            {"genre": self.genre.pk, "weight": "nan"},
        ):
            self.assertEqual(
                self.client.post(BASE + "taste-profiles", payload).status_code, 400
            )

    def test_recalculate_rate_limit_and_isolation(self):
        for _ in range(2):
            self.assertEqual(
                self.client.post(BASE + "taste-profiles/recalculate").status_code, 202
            )
        response = self.client.post(BASE + "taste-profiles/recalculate")
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)
        self.client.force_authenticate(self.other)
        self.assertEqual(
            self.client.post(BASE + "taste-profiles/recalculate").status_code, 202
        )

    def test_progress_rate_limit(self):
        job = self.job()
        for _ in range(60):
            self.assertEqual(
                self.client.get(f"{BASE}imports/{job.pk}/progress").status_code, 200
            )
        self.assertEqual(
            self.client.get(f"{BASE}imports/{job.pk}/progress").status_code, 429
        )

    def test_permissions(self):
        request = APIRequestFactory().post("/")
        request.user = self.user
        view = SimpleNamespace(action="retry")
        job = self.job(status="failed")
        self.assertTrue(IsOwner().has_object_permission(request, view, job))
        self.assertTrue(ImportJobEditable().has_object_permission(request, view, job))
        job.status = "processing"
        self.assertFalse(ImportJobEditable().has_object_permission(request, view, job))
        request.user = self.other
        self.assertFalse(IsOwner().has_object_permission(request, view, job))
        request.user.is_staff = True
        self.assertTrue(IsAdminOrSystemWrite().has_permission(request, view))
        self.assertFalse(IsOwner().has_object_permission(request, view, job))

    def test_translations(self):
        for language, expected in (("ru", "Отменён"), ("kk", "Бас тартылды")):
            with translation.override(language):
                self.assertEqual(
                    ImportJob(status="cancelled").get_status_display(), expected
                )
                self.assertNotEqual(
                    str(IsOwner.message), "You can access only your own preferences."
                )


class RedisLeaseTests(TestCase):
    def test_token_owned_acquisition_refresh_and_release(self):
        # Exercise the real Lua scripts against Redis when an isolated URL is supplied.
        import os

        if not os.environ.get("MOVIENIGHT_TEST_REDIS_URL"):
            self.skipTest("Set MOVIENIGHT_TEST_REDIS_URL for real Redis integration")
        with override_settings(REDIS_URL=os.environ["MOVIENIGHT_TEST_REDIS_URL"]):
            token = acquire_import_lock(987654321)
            try:
                self.assertIsNotNone(token)
                self.assertIsNone(acquire_import_lock(987654321))
                self.assertFalse(refresh_import_lock(987654321, "wrong-token"))
                release_import_lock(987654321, "wrong-token")
                self.assertIsNone(acquire_import_lock(987654321))
                self.assertTrue(refresh_import_lock(987654321, token))
            finally:
                release_import_lock(987654321, token)
            token = acquire_import_lock(987654321)
            self.assertIsNotNone(token)
            release_import_lock(987654321, token)
            self.assertIn(str(987654321), lock_key(987654321))


class LegacyPreferencesMigrationTests(TransactionTestCase):
    def test_legacy_data_survives_upgrade(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        old_target = [("preferences", "0001_initial")]
        new_target = [("preferences", "0003_alter_tasteprofile_options_and_more")]
        user = get_user_model().objects.create_user("legacy@test.com", "legacy", "test")
        movie = Movie.objects.create(
            tmdb_id=777, title="Legacy", original_title="Legacy", year=2000
        )
        genre = Genre.objects.create(tmdb_id=777, name="Legacy")
        executor = MigrationExecutor(connection)
        executor.migrate(old_target)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(new_target))
        old_apps = executor.loader.project_state(old_target).apps
        job = old_apps.get_model("preferences", "ImportJob").objects.create(
            user_id=user.pk, file="imports/legacy.csv", status="falied"
        )
        old_apps.get_model("preferences", "UserRating").objects.create(
            user_id=user.pk,
            movie_id=movie.pk,
            raw_rating=8,
            normalized_rating=8,
            source="manual",
            review=None,
        )
        watchlist = old_apps.get_model("preferences", "WatchlistItem").objects.create(
            user_id=user.pk,
            movie_id=movie.pk,
        )
        old_apps.get_model("preferences", "TasteProfile").objects.create(
            user_id=user.pk,
            person_id=genre.pk,
            weight=0.5,
        )
        executor = MigrationExecutor(connection)
        executor.migrate(new_target)
        new_apps = executor.loader.project_state(new_target).apps
        self.assertEqual(
            new_apps.get_model("preferences", "ImportJob")
            .objects.get(pk=job.pk)
            .status,
            "failed",
        )
        self.assertEqual(
            new_apps.get_model("preferences", "UserRating").objects.get().review, ""
        )
        upgraded_watchlist = new_apps.get_model(
            "preferences", "WatchlistItem"
        ).objects.get()
        self.assertEqual(upgraded_watchlist.created_at, watchlist.added_at)
        self.assertFalse(
            new_apps.get_model("preferences", "TasteProfile").objects.exists()
        )
