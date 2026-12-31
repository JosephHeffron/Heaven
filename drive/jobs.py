"""Run every minute by `manage.py jobs`."""

import hashlib

from drive import actions, storage
from drive.models import Item


def every_minute(now):
    actions.drop_old_uploads(now)
    actions.empty_trash(now)
    fingerprint()


def fingerprint():
    """Reads each new file once and notes its SHA-256, so that backups can prove a copy is right."""
    for item in Item.objects.filter(sha256="").order_by("made_at")[:200]:
        try:
            with storage.file_path(item.pk).open("rb") as file:
                found = hashlib.file_digest(file, "sha256").hexdigest()
        except FileNotFoundError:
            continue
        Item.objects.filter(pk=item.pk).update(sha256=found)
