from config import project
from core.access import can


def shell(request):
    """The name and menu, on every page."""
    user = getattr(request, "user", None)
    match = getattr(request, "resolver_match", None)
    here = match.view_name if match else ""
    # The front page is the first place in the menu, and a folder is part of the place it is in.
    here = project.NAV[0][1] if here == "home" else here.removesuffix("-folder")
    menu = [
        {"label": label, "page": page, "icon": icon, "current": page == here}
        for label, page, role, icon in project.NAV
        if user is not None and can(user, role)
    ]
    return {"project": project, "menu": menu}
