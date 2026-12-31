"""The data folder. Files are kept under generated ids, never under a name somebody typed.

files/     finished uploads, named by the id of their Item. Never changed once they are there.
partial/   uploads still on their way, named by the id of their Upload
thumbs/    small pictures. Can be deleted: they are made again when needed.
"""

import fcntl
import os
import shutil
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

BUFFER = 256 * 1024
FOLDERS = ("files", "partial", "thumbs")


class Busy(Exception):
    pass


class Full(Exception):
    """The disk has no room, counting the space that is always kept free."""


def _place(folder: str, id) -> Path:
    return settings.DATA_DIR / folder / id.hex


def file_path(id) -> Path:
    return _place("files", id)


def partial_path(id) -> Path:
    return _place("partial", id)


def thumb_path(id) -> Path:
    return _place("thumbs", id)


def prepare(data: Path) -> None:
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in FOLDERS:
        (data / name).mkdir(mode=0o700, exist_ok=True)
    (data / settings.DATA_READY.name).write_text("Heaven keeps its database and files here.\n")


def free() -> int:
    return shutil.disk_usage(settings.DATA_DIR).free


def need_room(size: int, promised: int = 0) -> None:
    if free() - promised - size < settings.MIN_FREE_BYTES:
        raise Full


@contextmanager
def locked(path: Path, *, alone: bool, wait: bool = False):
    """Opens a file for writing. Writers share it; whoever finishes or deletes it is alone."""
    with path.open("r+b") as file:
        how = (fcntl.LOCK_EX if alone else fcntl.LOCK_SH) | (0 if wait else fcntl.LOCK_NB)
        try:
            fcntl.flock(file, how)
        except BlockingIOError:
            raise Busy from None
        yield file


@contextmanager
def nothing_is_deleted(*, wait: bool):
    """Held by a backup, and by whatever deletes files for good."""
    path = settings.DATA_DIR / ".deleting"
    path.touch(mode=0o600)
    with locked(path, alone=True, wait=wait):
        yield


def sync_folder(path: Path) -> None:
    """So that a new name is still there after a power cut."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def duplicate(source: Path, target: Path, size: int) -> None:
    """A second name for the same bytes, which takes no space. Files never change, so that is as
    good as a copy. Disks that cannot do it get a real copy."""
    try:
        os.link(source, target)
    except OSError:
        need_room(size)
        part = target.with_name(f"{target.name}.part")
        try:
            shutil.copyfile(source, part)
            with part.open("rb+") as file:
                os.fsync(file.fileno())
            part.rename(target)
        finally:
            part.unlink(missing_ok=True)
    sync_folder(target.parent)
