"""Two-step sign-in: a code from an app on the person's phone, after their password (RFC 6238)."""

import base64
import hmac
import secrets
import struct
import time
from hashlib import sha1, sha256
from urllib.parse import quote, urlencode

import segno
from django.db import transaction

from accounts.models import User
from config import project

SECONDS = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    # SHA-1 is what the phone apps expect. Its weakness does not matter for an HMAC.
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), sha1).digest()
    start = digest[-1] & 15
    number = struct.unpack(">I", digest[start : start + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def matching_step(secret: str, code: str, after: int = 0) -> int | None:
    """The moment this code belongs to: now, or half a minute off either way."""
    now = int(time.time()) // SECONDS
    for step in (now, now - 1, now + 1):
        if step > after and hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def picture(user, secret: str) -> str:
    """A QR code for the phone, as an address that fits in an <img>."""
    label = quote(f"{project.NAME}:{user.email}")
    query = urlencode({"secret": secret, "issuer": project.NAME})
    code = segno.make(f"otpauth://totp/{label}?{query}", error="m")
    return code.svg_data_uri(scale=5, light="#fff")


@transaction.atomic
def turn_on(user, secret: str, step: int) -> list[str]:
    """Returns codes for when the phone is lost. Only hashes are kept, so this is the one time."""
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(8)]
    user.totp_secret, user.totp_step = secret, step
    user.recovery = [_hash(code) for code in codes]
    user.save(update_fields=["totp_secret", "totp_step", "recovery"])
    return codes


def turn_off(user) -> None:
    user.totp_secret, user.recovery = "", []
    user.save(update_fields=["totp_secret", "recovery"])


@transaction.atomic
def check(user, given: str) -> bool:
    """A code from the phone or a recovery code. Each works once."""
    # SQLite lets in one writer at a time, so the same code sent twice is accepted once.
    user = User.objects.get(pk=user.pk)
    given = "".join(given.split()).lower()
    if not user.two_step:
        return False
    step = matching_step(user.totp_secret, given, after=user.totp_step)
    if step is not None:
        user.totp_step = step
        user.save(update_fields=["totp_step"])
        return True
    if _hash(given) in user.recovery:
        user.recovery.remove(_hash(given))
        user.save(update_fields=["recovery"])
        return True
    return False


def _hash(code: str) -> str:
    # 48 random bits each, and few tries: a fast hash is enough.
    return sha256(code.encode()).hexdigest()
