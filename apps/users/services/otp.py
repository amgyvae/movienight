import secrets
import string

from apps.core.constants import TTL_OTP
from apps.core.redis import make_key, redis_client
from apps.users.constants import MAX_OTP_ATTEMPTS, OTP_LENGTH


class OtpLockedError(Exception):
    """Too many incorrect attempts to enter the code."""


def otp_key(purpose: str, user_id: int) -> str:
    """Redis key of the code."""
    return make_key('users', 'otp', purpose, user_id)


def attempts_key(purpose: str, user_id: int) -> str:
    """Redis key of the failed attempts counter."""
    return make_key('users', 'otp_attempts', purpose, user_id)


def issue_otp(user_id: int, purpose: str) -> None:
    """Generate a code and keep it in Redis for TTL_OTP seconds."""
    code = ''.join(secrets.choice(string.digits) for _unused in range(OTP_LENGTH))
    client = redis_client()
    client.set(otp_key(purpose, user_id), code, ex=TTL_OTP)
    client.delete(attempts_key(purpose, user_id))


def read_otp(user_id: int, purpose: str) -> str | None:
    """Return the current code or None if it has expired."""
    return redis_client().get(otp_key(purpose, user_id))


def verify_otp(user_id: int, purpose: str, code: str) -> bool:
    """Check the code. Raise OtpLockedError after MAX_OTP_ATTEMPTS wrong tries."""
    client = redis_client()
    attempts = client.incr(attempts_key(purpose, user_id))
    client.expire(attempts_key(purpose, user_id), TTL_OTP)
    if attempts > MAX_OTP_ATTEMPTS:
        raise OtpLockedError
    stored = client.get(otp_key(purpose, user_id))
    # Compare as bytes: compare_digest() raises TypeError for non-ASCII str input.
    if stored is not None and secrets.compare_digest(stored.encode(), code.encode()):
        client.delete(otp_key(purpose, user_id), attempts_key(purpose, user_id))
        return True
    return False
