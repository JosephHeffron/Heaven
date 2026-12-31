"""What people did, for the admin to look back on."""

from core.models import Event


def record(who, action: str, about: object = "") -> None:
    """`record(request.user, "Removed post", post)`. Leave out private text: admins read this."""
    known = who if who is not None and who.is_authenticated else None
    Event.objects.create(who=known, action=action, about=str(about)[:200])
