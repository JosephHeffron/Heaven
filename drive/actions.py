"""Everything that changes files or folders. Views check who is asking before they call these."""

import errno
import os
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from core.history import record
from drive import names, storage
from drive.models import Folder, Item, Upload

MOST_UPLOADS = 200


class Refused(Exception):
    """Says why, in words for the person. `status` is for the browser."""

    status = 400

    def __init__(self, why, status=None, **more):
        super().__init__(why)
        self.status = status or self.status
        self.more = more


class Taken(Refused):
    """There is a file with this name. Carries the name that would keep both."""

    status = 409

    def __init__(self, name, free):
        super().__init__(f"There is already a file called “{name}” here.", taken=True, free=free)
        self.free = free


def is_full():
    return Refused(
        "There is not enough space left on the family's disk. Nothing that was there has changed. "
        "Tell an admin.",
        507,
    )


def _taken(owner, folder):
    return set(
        Item.objects.there().filter(owner=owner, folder=folder).values_list("key", flat=True)
    )


def free_name(name, owner, folder):
    return names.numbered(name, _taken(owner, folder))


def settle_name(name, owner, folder, *, keep_both=False, besides=None):
    """The name to use, or Taken."""
    try:
        name = names.checked(name)
    except names.BadName as why:
        raise Refused(str(why)) from None
    same = Item.objects.there().filter(owner=owner, folder=folder, key=names.key(name))
    if besides:
        same = same.exclude(pk=besides.pk)
    if not same.exists():
        return name
    free = free_name(name, owner, folder)
    if keep_both:
        return free
    raise Taken(name, free)


# Uploads. Bytes go to partial/, and only a complete one becomes a file that anybody can see.


@transaction.atomic
def start(user, owner, folder, name, size, keep_both=False):
    if size > settings.MAX_FILE_BYTES:
        most = settings.MAX_FILE_BYTES // (1024 * 1024)
        most = f"{most / 1024:g} GB" if most >= 1024 else f"{most} MB"
        raise Refused(f"This file is too big. The most is {most}.", 413)
    name = settle_name(name, owner, folder, keep_both=keep_both)
    if Upload.objects.filter(by=user).count() >= MOST_UPLOADS:
        raise Refused("Too many unfinished uploads. Try again tomorrow, or ask an admin.", 429)
    waiting = Upload.objects.aggregate(all=Sum(F("size") - F("received")))["all"] or 0
    try:
        storage.need_room(size, promised=waiting)
        upload = Upload.objects.create(
            by=user, owner=owner, folder=folder, name=name, size=size, keep_both=keep_both
        )
        storage.partial_path(upload.pk).touch(mode=0o600, exist_ok=False)
    except (storage.Full, OSError) as error:
        raise _disk(error) from None
    return upload


def write(upload, offset, length, read):
    """Adds one piece. `read(n)` gives bytes from the connection, which can break at any moment:
    until the whole piece is there `received` stays, and the same piece is sent again."""
    if length <= 0 or length > settings.CHUNK_BYTES or offset + length > upload.size:
        raise Refused("That piece does not fit. Cancel this upload and start it again.")
    try:
        storage.need_room(length)
        with storage.locked(storage.partial_path(upload.pk), alone=False) as file:
            # Asked again now that nobody can finish it.
            upload = Upload.objects.filter(pk=upload.pk).first()
            if upload is None:
                raise gone()
            if offset != upload.received:
                raise Refused("Continue from here.", 409, received=upload.received)
            file.seek(offset)
            left = length
            while left:
                data = read(min(left, storage.BUFFER))
                if not data:
                    raise Refused("The connection broke. Try again.", received=offset)
                file.write(data)
                left -= len(data)
    except storage.Busy:
        raise busy() from None
    except (storage.Full, FileNotFoundError, OSError) as error:
        raise _disk(error) from None
    Upload.objects.filter(pk=upload.pk, received=offset).update(
        received=offset + length, touched_at=timezone.now()
    )
    return offset + length


def finish(upload, keep_both=False):
    """Publishes a complete upload, or changes nothing."""
    partial, final = storage.partial_path(upload.pk), storage.file_path(upload.pk)
    if not partial.exists() and final.exists():
        # The power went between moving the file and writing it down. Do the second part.
        final.rename(partial)
    try:
        with storage.locked(partial, alone=True) as file:
            os.fsync(file.fileno())
            moved = False
            try:
                with transaction.atomic():
                    upload = Upload.objects.filter(pk=upload.pk).first()
                    if upload is None:
                        raise gone()
                    if not upload.received == upload.size == os.fstat(file.fileno()).st_size:
                        raise Refused("It is not complete yet.", 409, received=upload.received)
                    name = settle_name(
                        upload.name,
                        upload.owner,
                        upload.folder,
                        keep_both=keep_both or upload.keep_both,
                    )
                    item = Item.objects.create(
                        pk=upload.pk,
                        owner=upload.owner,
                        folder=upload.folder,
                        name=name,
                        by=upload.by,
                        size=upload.size,
                    )
                    upload.delete()
                    partial.rename(final)
                    moved = True
                    storage.sync_folder(final.parent)
            except BaseException:
                if moved:
                    final.rename(partial)
                raise
    except storage.Busy:
        raise busy() from None
    except FileNotFoundError:
        raise gone() from None
    return item


def cancel(upload):
    partial = storage.partial_path(upload.pk)
    upload.delete()
    partial.unlink(missing_ok=True)


def gone():
    return Refused("This upload is no longer here. Start it again.", 404)


def busy():
    return Refused("One moment, the last piece is still being saved.", 423)


def _disk(error):
    if isinstance(error, storage.Full) or getattr(error, "errno", 0) in (
        errno.ENOSPC,
        errno.EDQUOT,
    ):
        return is_full()
    if isinstance(error, FileNotFoundError):
        return gone()
    return error


# Files


def rename(item, name):
    with transaction.atomic():
        item.name = settle_name(name, item.owner, item.folder, besides=item)
        item.save(update_fields=["name", "key"])


def trash(item, by):
    item.trashed_at, item.trashed_by = timezone.now(), by
    item.save(update_fields=["trashed_at", "trashed_by"])
    if item.owner_id is None and item.by_id != by.pk:
        record(by, "Moved to Trash a shared file of somebody else:", item.name)


def restore(item, by):
    """Back where it was. If its name was taken meanwhile it gets a number, and both stay."""
    with transaction.atomic():
        item.name = free_name(item.name, item.owner, item.folder)
        item.trashed_at = item.trashed_by = None
        item.save(update_fields=["name", "key", "trashed_at", "trashed_by"])
    if item.owner_id is None and item.by_id != by.pk:
        record(by, "Restored a shared file of somebody else:", item.name)


def share(item, folder, name, by):
    """Copies a private file to Family Drive. The private one stays as it is."""
    copy = None
    try:
        with transaction.atomic():
            name = settle_name(name, None, folder)
            copy = Item.objects.create(
                owner=None, folder=folder, name=name, by=by, size=item.size, sha256=item.sha256
            )
            storage.duplicate(storage.file_path(item.pk), storage.file_path(copy.pk), item.size)
    except BaseException as error:
        if copy:
            storage.file_path(copy.pk).unlink(missing_ok=True)
        if isinstance(error, (storage.Full, OSError)):
            raise _disk(error) from None
        raise
    return copy


# Folders


def _folder_name(name):
    try:
        return names.checked(name.strip())
    except names.BadName as why:
        raise Refused(str(why)) from None


def _save_folder(folder):
    try:
        with transaction.atomic():
            folder.save()
    except IntegrityError:
        raise Refused(f"There is already a folder called “{folder.name}” here.") from None
    return folder


def new_folder(owner, parent, name, by):
    return _save_folder(Folder(owner=owner, parent=parent, name=_folder_name(name), by=by))


def rename_folder(folder, name):
    folder.name = _folder_name(name)
    return _save_folder(folder)


@transaction.atomic
def remove_folder(folder, by):
    if folder.folders.exists() or folder.items.there().exists():
        raise Refused("Only an empty folder can be removed. This one has something in it.")
    # What is in Trash from here goes back to the folder above when it is restored.
    folder.items.update(folder=folder.parent)
    if folder.owner_id is None:
        record(by, "Removed the shared folder", folder.name)
    folder.delete()


# On a timer


def drop_old_uploads(now):
    for upload in Upload.objects.filter(
        touched_at__lt=now - timedelta(hours=settings.UPLOAD_HOURS)
    ):
        # Moved but never written down, so nobody ever saw it. See `finish`.
        if not Item.objects.filter(pk=upload.pk).exists():
            storage.file_path(upload.pk).unlink(missing_ok=True)
        cancel(upload)
    # Those whose folder was removed.
    old = (now - timedelta(hours=1)).timestamp()
    known = {pk.hex for pk in Upload.objects.values_list("pk", flat=True)}
    for path in (settings.DATA_DIR / "partial").iterdir():
        if path.name not in known and path.stat().st_mtime < old:
            path.unlink(missing_ok=True)


def empty_trash(now):
    """Deletes for good what has been in Trash long enough. Waits while a backup is running."""
    if not settings.TRASH_DAYS:
        return
    since = now - timedelta(days=settings.TRASH_DAYS)
    try:
        with storage.nothing_is_deleted(wait=False):
            for pk in list(Item.objects.filter(trashed_at__lt=since).values_list("pk", flat=True)):
                with transaction.atomic():
                    # Asked again: somebody may have restored it a moment ago.
                    item = Item.objects.filter(pk=pk, trashed_at__lt=since).first()
                    if item:
                        # First the bytes. If the power goes now, the next round does the rest.
                        storage.file_path(pk).unlink(missing_ok=True)
                        storage.thumb_path(pk).unlink(missing_ok=True)
                        item.delete()
    except storage.Busy:
        pass
