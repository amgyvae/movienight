from celery.schedules import crontab

BEAT_SCHEDULE = {
    "rooms-close-stale-rooms": {
        "task": "apps.rooms.tasks.close_stale_rooms",
        "schedule": crontab(minute=0),  # every hour
    },
}
