"""Small pictures. The browser never gets an original to show: it gets a new JPEG that we drew."""

import threading
import warnings

from PIL import Image, ImageOps

from drive import storage
from drive.models import Item

SIDE = 320
# By what the file is, not by what it is called.
FORMATS = ("JPEG", "PNG", "GIF", "WEBP")
# A JPEG is read at a small size to begin with, the others whole: 40 million pixels is 160 MB.
MOST_PIXELS = {"JPEG": 170_000_000}
MOST_PIXELS_OTHERS = 40_000_000
# One at a time in each process, so that a page full of new photos does not fill the memory.
_one = threading.Lock()


def path_for(item: Item):
    """Where the small picture is, made now if it has to be. None: there is none to show."""
    if not item.has_preview:
        return None
    thumb = storage.thumb_path(item.pk)
    if thumb.exists():
        return thumb
    with _one:
        if thumb.exists():
            return thumb
        try:
            _draw(storage.file_path(item.pk), thumb)
        except Exception:
            # Broken, too large, or not a picture at all. The original can still be downloaded.
            Item.objects.filter(pk=item.pk).update(no_preview=True)
            return None
    return thumb


def _draw(source, target):
    part = target.with_name(f"{target.name}.part")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        with Image.open(source, formats=FORMATS) as picture:
            most = MOST_PIXELS.get(picture.format, MOST_PIXELS_OTHERS)
            if picture.width * picture.height > most:
                raise ValueError("too many pixels")
            picture.draft("RGB", (SIDE * 2, SIDE * 2))
            picture.thumbnail((SIDE * 2, SIDE * 2))
            small = ImageOps.exif_transpose(picture).convert("RGBA")
            small.thumbnail((SIDE, SIDE))
    flat = Image.new("RGB", small.size, "white")
    flat.paste(small, mask=small.getchannel("A"))
    # A new picture, so nothing hidden in the original, such as where it was taken, comes along.
    flat.save(part, "JPEG", quality=80)
    part.rename(target)
