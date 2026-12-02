from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.users.models import Friendship
from apps.users.services.friends import invalidate_friends


@receiver([post_save, post_delete], sender=Friendship)
def reset_friends_cache(sender: type[Friendship], instance: Friendship, **kwargs: Any) -> None:
    """Drop the cached friend lists of both users when a friendship changes."""
    invalidate_friends(instance.from_user_id, instance.to_user_id)
