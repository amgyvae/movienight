import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.core.language import language_key
from apps.core.redis import redis_client
from apps.users.models import User


@pytest.mark.django_db
def test_header_language_for_anonymous():
    response = APIClient().get('/api/users/me/', HTTP_ACCEPT_LANGUAGE='kk')
    assert response['Content-Language'] == 'kk'
    

@pytest.mark.django_db
def test_user_language_from_token_is_cached_in_redis():
    user = User.objects.create_user(username='margo', email='margo@movienight.com', 
                                    password='margo2006', preferred_language='ru')
    token = AccessToken().for_user(user)
    response = APIClient().get('/api/users/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
    assert response['Content-Language'] ==' ru'
    assert redis_client().get(language_key(user.pk)) == 'ru'
    
    
@pytest.mark.django_db
def test_unsupported_header_falls_back_to_english():
    response = APIClient.get('/api/users/me/', HTTP_ACCEPT_LANGUAGE='fr')
    assert response['Content-Language'] == 'en'
     
