from celery.schedules import crontab

BEAT_SCHEDULE = {
    "voting-finalize-expired-sessions": {
        "task": "apps.voting.tasks.finalize_expired_sessions",
        "schedule": crontab(minute="*/5"),  # every 5 minutes
    },
}
