import secrets 
import string

from apps.core.constants import TTL_OTP
from apps.core.redis import make_key, redis_client
from apps.users.constants import MAX_OTP_ATTEMPTS, OTP_LENGTH


class OtpLockedError(Exception):
    """A lot of inccorect attempts."""
    

def otp_key(purpose: str, user_id: int) -> str:
    return make_key('users', 'otp', purpose, user_id)


def attempts_key(purpose: str, user_id: int) -> str:
    return make_key('users', 'otp_attempts', purpose, user_id)


def issue_otp(user_id: int, purpose: str) -> None:
    """Generate code and put in Redis for TTL_OTP seconds."""
    code = ''.join(secrets.choice(string.digits) for _ in range(OTP_LENGTH))
    client = redis_client()
    client.set(otp_key(purpose, user_id), code, ex=TTL_OTP)
    client.delete(attempts_key(purpose, user_id))
    
    
def read_otp(user_id: int, purpose: str) -> str | None:
    return redis_client().get(otp_key(purpose, user_id))


def verify_otp(user_id: int, purpose: str, code: str) -> bool:
    client = redis_client()
    attempts = client.incr(attempts_key(purpose, user_id))
    client.expire(attempts_key(purpose, user_id), TTL_OTP)
    if attempts > MAX_OTP_ATTEMPTS:
        raise OtpLockedError
    stored = client.get(otp_key(purpose, user_id))
    if stored is not None and secrets.compare_digest(stored, code):
        client.delete(otp_key(purpose, user_id), attempts_key(purpose, user_id))
        return True
    return False