from config import project
from core.access import can


def shell(request):
    """The name and menu, on every page."""
    user = getattr(request, "user", None)
    match = getattr(request, "resolver_match", None)
    here = match.view_name if match else ""
    menu = [
        {"label": label, "page": page, "current": page == here}
        for label, page, role in project.NAV
        if user is not None and can(user, role)
    ]
    return {"project": project, "menu": menu}
