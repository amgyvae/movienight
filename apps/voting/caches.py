import json
import uuid
from functools import lru_cache

import redis
from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from apps.voting.models import Candidate, Vote


class VotingCache:
    TALLY_PREFIX = "movienight:voting:tally"
    PROGRESS_PREFIX = "movienight:voting:progress"
    FINALIZE_LOCK_PREFIX = "movienight:voting:finalize_lock"
    CANDIDATES_PREFIX = "movienight:voting:candidates"
    TALLY_GRACE_SECONDS = 60 * 60
    CANDIDATE_TTL_SECONDS = 60 * 60
    FINALIZE_LOCK_SECONDS = 60

    @classmethod
    @lru_cache(maxsize=1)
    def client(cls):
        return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)

    @classmethod
    def tally_key(cls, session_id):
        return f"{cls.TALLY_PREFIX}:{session_id}"

    @classmethod
    def progress_key(cls, session_id, user_id):
        return f"{cls.PROGRESS_PREFIX}:{session_id}:{user_id}"

    @classmethod
    def finalize_lock_key(cls, session_id):
        return f"{cls.FINALIZE_LOCK_PREFIX}:{session_id}"

    @classmethod
    def candidates_key(cls, session_id, language):
        return f"{cls.CANDIDATES_PREFIX}:{session_id}:{language}"

    @classmethod
    def session_ttl(cls, session):
        seconds_left = (session.expires_at - timezone.now()).total_seconds()
        return max(1, int(seconds_left) + cls.TALLY_GRACE_SECONDS)

    @classmethod
    def ensure_tally(cls, session):
        client = cls.client()
        key = cls.tally_key(session.pk)
        candidate_ids = list(
            Candidate.objects.filter(session=session).values_list("pk", flat=True)
        )
        cached_scores = client.hgetall(key)
        missing_ids = [
            candidate_id
            for candidate_id in candidate_ids
            if str(candidate_id) not in cached_scores
        ]
        if missing_ids:
            scores = {str(candidate_id): 0 for candidate_id in missing_ids}
            vote_counts = (
                Vote.objects.filter(
                    candidate_id__in=missing_ids,
                    value=Vote.VALUE_LIKE,
                )
                .values("candidate_id")
                .annotate(total=Count("pk"))
            )
            for row in vote_counts:
                scores[str(row["candidate_id"])] = row["total"]
            client.hset(key, mapping=scores)
        client.expire(key, cls.session_ttl(session))
        return {
            int(candidate_id): int(score)
            for candidate_id, score in client.hgetall(key).items()
        }

    @classmethod
    def change_tally(cls, session, candidate_id, delta):
        client = cls.client()
        key = cls.tally_key(session.pk)
        value = client.eval(
            "if redis.call('exists', KEYS[1]) == 0 then return -1 end; "
            "local count = redis.call('hincrby', KEYS[1], ARGV[1], ARGV[2]); "
            "if count < 0 then redis.call('hset', KEYS[1], ARGV[1], 0); "
            "return 0 end; return count",
            1,
            key,
            candidate_id,
            delta,
        )
        if value == -1:
            cls.ensure_tally(session)
            return
        client.expire(key, cls.session_ttl(session))

    @classmethod
    def get_tally(cls, session):
        return cls.ensure_tally(session)

    @classmethod
    def mark_voted(cls, session, user_id, candidate_id):
        client = cls.client()
        key = cls.progress_key(session.pk, user_id)
        client.sadd(key, candidate_id)
        client.expire(
            key, max(1, int((session.expires_at - timezone.now()).total_seconds()))
        )

    @classmethod
    def unmark_voted(cls, session, user_id, candidate_id):
        client = cls.client()
        key = cls.progress_key(session.pk, user_id)
        client.srem(key, candidate_id)
        client.expire(
            key, max(1, int((session.expires_at - timezone.now()).total_seconds()))
        )

    @classmethod
    def clear_progress(cls, session_id, user_ids):
        client = cls.client()
        if user_ids:
            client.delete(
                *[cls.progress_key(session_id, user_id) for user_id in user_ids]
            )

    @classmethod
    def get_progress(cls, session_id, user_id):
        return cls.client().smembers(cls.progress_key(session_id, user_id))

    @classmethod
    def set_candidates(cls, session_id, language, candidates):
        cls.client().set(
            cls.candidates_key(session_id, language),
            json.dumps(candidates, ensure_ascii=False),
            ex=cls.CANDIDATE_TTL_SECONDS,
        )

    @classmethod
    def get_candidates(cls, session_id, language):
        value = cls.client().get(cls.candidates_key(session_id, language))
        return json.loads(value) if value else None

    @classmethod
    def invalidate_candidates(cls, session_id):
        client = cls.client()
        for language in ("en", "ru", "kk"):
            client.delete(cls.candidates_key(session_id, language))

    @classmethod
    def acquire_finalize_lock(cls, session_id):
        token = uuid.uuid4().hex
        acquired = cls.client().set(
            cls.finalize_lock_key(session_id),
            token,
            nx=True,
            ex=cls.FINALIZE_LOCK_SECONDS,
        )
        return token if acquired else None

    @classmethod
    def release_finalize_lock(cls, session_id, token):
        cls.client().eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end",
            1,
            cls.finalize_lock_key(session_id),
            token,
        )

    @classmethod
    def clear_session(cls, session_id, candidate_ids, user_ids=None):
        client = cls.client()
        client.delete(cls.tally_key(session_id))
        if user_ids is None:
            user_ids = (
                Vote.objects.filter(candidate_id__in=candidate_ids)
                .values_list("user_id", flat=True)
                .distinct()
            )
        cls.clear_progress(session_id, user_ids)
        cls.invalidate_candidates(session_id)

    @classmethod
    def retain_final_tally(cls, session):
        cls.ensure_tally(session)
        cls.client().expire(
            cls.tally_key(session.pk),
            cls.TALLY_GRACE_SECONDS,
        )
