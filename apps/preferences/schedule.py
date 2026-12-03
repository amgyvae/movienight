from celery.schedules import crontab

BEAT_SCHEDULE = {
    "preferences-retry-unmatched-hourly": {
        "task": "apps.preferences.tasks.retry_unmatched_entries",
        "schedule": crontab(minute=0),
    },
}
