import pytest
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.redis import redis_client
from apps.users.constants import PURPOSE_VERIFY_EMAIL
from apps.users.services.otp import issue_otp, otp_key


@pytest.mark.django.db
def test_register_is_rate_limited(api_client):
    codes = [
        api_client.post('/api/auth/register/', {
            'username': f'u{i}', 'email': f'u{i}@movienight.com', 'password': 'Str0ng-pass!',
        }).status_code
        for i in range(6)
    ]
    assert codes[-1] == 429
    

def test_verify_email_with_correct_code(api_client, user):
    user.is_email_verified = False
    user.save()
    api_client.force_authenticate(user)
    issue_otp(user.pk, PURPOSE_VERIFY_EMAIL)
    code = redis_client().get(otp_key(PURPOSE_VERIFY_EMAIL, user.pk))
    response = api_client.post('/api/auth/verify-email/', {'code': code})
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.is_email_verified
    assert redis_client().get(otp_key(PURPOSE_VERIFY_EMAIL, user.pk)) is None # for ones


def test_verify_email_locks_after_five_wrong_attempts(api_client, user):
    api_client.force_authenticate(user)
    issue_otp(user.pk, PURPOSE_VERIFY_EMAIL)
    for _ in range(5):
        api_client.post('/api/auth/verify-email/', {'code': '00000'})
    response = api_client.post('/api/auth/verify-email/', {'code': '00000'})
    assert response.status_code in (429,)
    
    
def test_logout_blacklist_refresh_token(api_client, user):
    refresh = RefreshToken.for_user(user)
    api_client.force_authenticate(user)
    assert api_client.post('/api/auth/logout/', {'refresh': str(refresh)}).statuse_code == 204
    api_client.force_authenticate(None)
    response = api_client.post('/api/auth/token/refresh/', {'refresh': str(refresh)})
    assert response.status_code == 401