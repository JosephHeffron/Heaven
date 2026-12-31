"""Icons and small touches for templates: {% load look %}. All of it is drawn here: no icon font,
nothing from another site."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Lines on a 24 by 24 grid. Fixed text, never anything a person typed.
ICONS = {
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-1a5 5 0 0 1 5-5h3'
    'a5 5 0 0 1 5 5v1"/>'
    '<path d="M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.4a5 5 0 0 1 3 4.6v1"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="10.5" rx="2.5"/>'
    '<path d="M8 10.5V7a4 4 0 0 1 8 0v3.5M12 14.8v2"/>',
    "trash": '<path d="M3.5 6h17M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2'
    'M5.5 6l.8 13a2 2 0 0 0 2 2h7.4a2 2 0 0 0 2-2l.8-13M10 10.5v6M14 10.5v6"/>',
    "search": '<circle cx="10.5" cy="10.5" r="7"/><path d="M15.7 15.7 21 21"/>',
    "upload": '<path d="M12 15V3.5M7.5 8 12 3.5 16.5 8M4 14v4a2.5 2.5 0 0 0 2.5 2.5h11'
    'A2.5 2.5 0 0 0 20 18v-4"/>',
    "download": '<path d="M12 3.5V15M7.5 10.5 12 15l4.5-4.5M4 14v4a2.5 2.5 0 0 0 2.5 2.5h11'
    'A2.5 2.5 0 0 0 20 18v-4"/>',
    "new-folder": '<path d="M3 6.5A2 2 0 0 1 5 4.5h4l2.5 2.5H19a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2H5'
    'a2 2 0 0 1-2-2zM12 10.5v5M9.5 13h5"/>',
    "more": '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>',
    "up": '<path d="M12 20V4.5M6 10.5l6-6 6 6"/>',
    "down": '<path d="M12 4v15.5M6 13.5l6 6 6-6"/>',
    "back": '<path d="m15 5-7 7 7 7"/>',
    "open": '<path d="m6 9.5 6 6 6-6"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "edit": '<path d="M4 20h4L19.5 8.5a2.5 2.5 0 0 0-4-4L4 16zM13.5 6.5l4 4"/>',
    "undo": '<path d="M8 5 4 9l4 4M4 9h10a5.5 5.5 0 0 1 0 11h-3"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5v-1a5 5 0 0 1 5-5h5'
    'a5 5 0 0 1 5 5v1"/>',
    "history": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "out": '<path d="M9.5 20.5H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h3.5M15 7.5l4.5 4.5-4.5 4.5'
    'M19.5 12H9"/>',
}

# What a file is drawn as, by its ending.
KINDS = {
    "pdf": "pdf",
    **dict.fromkeys("xls xlsx csv ods numbers tsv".split(), "sheet"),
    **dict.fromkeys("mov mp4 m4v avi mkv webm mpg 3gp".split(), "video"),
    **dict.fromkeys("doc docx odt rtf txt md pages".split(), "text"),
    **dict.fromkeys("mp3 m4a wav aac flac ogg".split(), "sound"),
    **dict.fromkeys("jpg jpeg png gif webp heic heif tif tiff bmp avif dng".split(), "picture"),
}
# The strong part of each. The page behind it is the same for all.
MARKS = {
    "pdf": '<rect x="0" y="19" width="31" height="13" rx="3"/>'
    '<text x="15.5" y="29" text-anchor="middle">PDF</text>',
    "sheet": '<rect x="10" y="17" width="20" height="16" rx="2.5"/>'
    '<path class="kind__cut" d="M10 22.5h20M10 27.7h20M17.5 22.5v10.5"/>',
    "video": '<rect x="9.5" y="17" width="21" height="16" rx="3.5"/>'
    '<path class="kind__light" d="M17.5 21.3v7.4l6-3.7z"/>',
    "text": '<path class="kind__line" d="M11 19h18M11 25h18M11 31h11"/>',
    "sound": '<path class="kind__line" d="M16 31V18l10-2v13"/>'
    '<circle cx="13.5" cy="31" r="3"/><circle cx="23.5" cy="29" r="3"/>',
    "picture": '<circle cx="14" cy="19" r="2.5"/><path d="M9 33l7-9 4.5 5.5 3-3.5L31 33z"/>',
    "other": '<path class="kind__line" d="M11 25h18"/>',
}


@register.simple_tag
def icon(name):
    """Only for the eye. Beside it there is always a word, or one for screen readers."""
    return format_html(
        '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{}</svg>',
        mark_safe(ICONS[name]),  # noqa: S308 - from the list above
    )


@register.simple_tag
def file_icon(ending):
    kind = KINDS.get(ending, "other")
    return format_html(
        '<svg class="kind kind--{}" viewBox="0 0 36 40" aria-hidden="true" focusable="false">'
        '<path class="kind__page" d="M8 0h17l11 11v25a4 4 0 0 1-4 4H8'
        'a4 4 0 0 1-4-4V4a4 4 0 0 1 4-4z"/>'
        '<path class="kind__fold" d="M25 0l11 11h-8a3 3 0 0 1-3-3z"/>{}</svg>',
        kind,
        mark_safe(MARKS[kind]),  # noqa: S308 - from the list above
    )


@register.simple_tag
def avatar(person, me, both=False):
    """One initial in a circle, or two with `both`. Yours is blue, the others keep a color each."""
    tint = 0 if person.pk == me.pk else person.pk % 4 + 1
    words = person.name.split() or ["?"]
    letters = words[0][0] + (words[-1][0] if both and len(words) > 1 else "")
    return format_html(
        '<span class="avatar avatar--{}" aria-hidden="true">{}</span>', tint, letters.upper()
    )


@register.filter
def stem(item):
    """The name without its ending, which is shown beside it and never cut off."""
    return item.name[: -len(item.dot_ending)] if item.dot_ending else item.name
