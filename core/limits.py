"""Limits on how often something may be tried, counted in the database so every process agrees."""

import random
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.models import Attempt


def address(request) -> str:
    """The visitor's address. Only the entry our own proxy added can be believed: the last one."""
    if settings.BEHIND_PROXY:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "")


def allow(what: str, who: object, most: int, minutes: int) -> bool:
    """Counts one try, and says whether it is within `most` in the last `minutes`.

    Written first and counted after, so tries at the same moment cannot miss each other.
    """
    key = _key(what, who)
    Attempt.objects.create(key=key)
    if random.random() < 0.01:  # noqa: S311 - only decides when to tidy up
        Attempt.objects.filter(at__lt=timezone.now() - timedelta(days=1)).delete()
    return _count(key, minutes) <= most


def forget(what: str, who: object) -> None:
    """Starts the count again, such as after the right password."""
    Attempt.objects.filter(key=_key(what, who)).delete()


def _count(key, minutes):
    since = timezone.now() - timedelta(minutes=minutes)
    return Attempt.objects.filter(key=key, at__gt=since).count()


def _key(what, who):
    # Hashed: the table then holds no addresses or emails.
    return salted_hmac(f"limit.{what}", str(who).strip().lower(), algorithm="sha256").hexdigest()
