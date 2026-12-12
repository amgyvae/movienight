from celery.schedules import crontab

BEAT_SCHEDULE = {
    "movies-sync-popular-movies": {
        "task": "apps.movies.tasks.sync_popular_movies",
        "schedule": crontab(hour=2, minute=0),  # every day at 02:00
    },
}
