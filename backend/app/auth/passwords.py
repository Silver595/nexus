import re
from functools import cache
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

PASSWORD_MIN = 15
PASSWORD_MAX = 128
USERNAME_MAX = 64
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


def normalize_username(value: str) -> str:
    username = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", username, flags=re.ASCII):
        raise ValueError("Use 3–64 letters, digits, underscores, periods, or hyphens.")
    return username


def validate_new_password(value: str) -> str:
    if not PASSWORD_MIN <= len(value) <= PASSWORD_MAX:
        raise ValueError("Use a password between 15 and 128 characters.")
    return value


@cache
def dummy_hash() -> str:
    return hasher.hash(token_urlsafe(32))


def password_matches(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
