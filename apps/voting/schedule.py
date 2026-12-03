BEAT_SCHEDULE = {
    "voting-finalize-expired-sessions": {
        "task": "apps.voting.tasks.finalize_expired_sessions",
        "schedule": 300,
    },
}
