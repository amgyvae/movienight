from celery.schedules import crontab

BEAT_SCHEDULE = {
    'users-delete-stale-friend-requests': {
        'task': 'apps.users.tasks.delete_stale_friend_requests',
        'schedule': crontab(hour=3, minute=0),
    },
    'users-purge-unverified-accounts': {
        'task': 'apps.users.tasks.purge_unverified_accounts',
        'schedule': crontab(hour=3, minute=30),
    },
}
