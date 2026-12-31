"""File and folder names: what is allowed, when two are the same, and the next free one."""

import unicodedata
from pathlib import PurePosixPath

MOST = 200
# These turn the direction of text around, so that "photo[turned]gpj.exe" reads as a picture.
TURNING = {chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A), 0x200E, 0x200F)}


class BadName(ValueError):
    """Says why, in words for the person."""


def checked(name: str) -> str:
    """The name exactly as given, or BadName. Names are only shown and sent back: nothing on the
    disk is ever called by them."""
    if not isinstance(name, str) or not name.strip():
        raise BadName("Give it a name.")
    if name in (".", "..") or "/" in name or "\\" in name:
        raise BadName("A name cannot be only dots, or contain / or \\.")
    if any(unicodedata.category(c) in ("Cc", "Cs") or c in TURNING for c in name):
        raise BadName("That name contains hidden characters. Rename it and try again.")
    if len(name) > MOST:
        raise BadName(f"That name is too long. Use {MOST} characters or fewer.")
    return name


def key(name: str) -> str:
    """The same for names that people would call the same: Photo.JPG and photo.jpg."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def numbered(name: str, taken: set[str]) -> str:
    """`photo (2).jpg` when photo.jpg is taken, and so on. `taken` holds keys."""
    if key(name) not in taken:
        return name
    ending = PurePosixPath(name).suffix[:20]
    stem = name[: len(name) - len(ending)] if ending else name
    number = 2
    while True:
        extra = f" ({number}){ending}"
        found = stem[: MOST - len(extra)] + extra
        if key(found) not in taken:
            return found
        number += 1
