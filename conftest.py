import fakeredis
import pytest
from rest_framework.test import APIClient

from apps.core.redis import redis_client
from settings.celery import app as celery_app


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    client = fakeredis.FakeStrictRedis(decode_responses=True)
    monkeypatch.setattr('apps.core.redis.Redis.from_url', lambda *args, **kwargs: client)
    redis_client.cache_clear()
    yield client
    client.flushall()
    redis_client.cache_clear()


@pytest.fixture(autouse=True)
def local_cache(settings):
    settings.CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
    from django.core.cache import cache
    cache.clear()


@pytest.fixture(autouse=True)
def eager_celery():
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(
        username='alice', email='alice@example.com', password='Str0ng-pass!', is_email_verified=True,
    )


@pytest.fixture
def other_user(django_user_model):
    return django_user_model.objects.create_user(
        username='bob', email='bob@example.com', password='Str0ng-pass!', is_email_verified=True,
    )


@pytest.fixture
def admin_user_fixture(django_user_model):
    return django_user_model.objects.create_user(
        username='root', email='root@example.com', password='x', is_staff=True,
    )