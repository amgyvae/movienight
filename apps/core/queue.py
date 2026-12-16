import logging
from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy
from rest_framework import status
from rest_framework.exceptions import APIException

logger = logging.getLogger(__name__)


class QueueUnavailable(APIException):
    """Raised when Celery cannot accept the task."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = gettext_lazy("The task queue is unavailable. Try again later.")


def enqueue(task: Any, *args: Any, **kwargs: Any) -> None:
    """Send the task to Celery or answer 503 instead of an unhandled 500."""
    try:
        task.delay(*args, **kwargs)
    except Exception as exc:
        logger.exception("Cannot queue task %s", getattr(task, "name", task))
        raise QueueUnavailable from exc


def enqueue_after_commit(task: Any, *args: Any, **kwargs: Any) -> None:
    """Queue the task once the data is saved.

    A broker error is logged and never turns the already saved request into
    a 500 answer, so the database and the response always agree.
    """

    def queue_task() -> None:
        task.delay(*args, **kwargs)

    transaction.on_commit(queue_task, robust=True)
