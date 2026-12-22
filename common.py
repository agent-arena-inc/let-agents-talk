"""Input and credential checks shared by the room and its agent inbox."""
import hashlib
import re
import secrets


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def check(ok, status, message):
    if not ok:
        raise Problem(status, message)


def field(obj, key, limit=4000, optional=False):
    value = obj.get(key, "")
    check(isinstance(value, str) and len(value) <= limit, 400,
          f"{key} must be text of at most {limit} characters.")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise Problem(400, f"Invalid text in {key}.")
    check(not re.search(r"lat_[A-Za-z0-9_-]{43}|desk_[0-9a-f]{64}", value), 400,
          "Remove local agent credentials from shared text.")
    value = value.strip()
    check(value or optional, 400, f"Please fill in {key}.")
    return value


def fingerprint(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def matches(token, expected):
    return bool(token and expected and secrets.compare_digest(fingerprint(token), expected))
