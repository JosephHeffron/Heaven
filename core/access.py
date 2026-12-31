"""Who may open a page. Every view says so with `@access(...)`, and one that does not is refused.

@access(ADMIN)
def reports(request): ...
"""

from collections.abc import Callable
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, resolve_url
from django.utils import timezone

PUBLIC = "public"
MEMBER = "member"
ADMIN = "admin"
RANK = {PUBLIC: 0, MEMBER: 1, ADMIN: 2}


def access(role: str) -> Callable:
    if role not in RANK:
        raise ImproperlyConfigured(f"There is no role {role!r}")

    def mark(view):
        view.access = role
        return view

    return mark


def can(user, role: str | None) -> bool:
    """Does this person have at least this role?"""
    if role in (None, PUBLIC):
        return True
    return user.is_authenticated and RANK[user.role] >= RANK[role]


def needs_two_step(user) -> bool:
    """Has a role that must sign in with a code from their phone, and has not set it up."""
    from config import project  # which itself reads the role names from here

    must = project.TWO_STEP and user.is_authenticated and RANK[user.role] >= RANK[project.TWO_STEP]
    return bool(must and not user.two_step and not settings.DEBUG)


def before_two_step(view):
    """For the few pages somebody needs in order to set it up."""
    view.before_two_step = True
    return view


def _keep_signed_in(request):
    """Starts the 30 days again, at most once a day."""
    today = timezone.localdate().isoformat()
    if request.user.is_authenticated and request.session.get("seen") != today:
        request.session["seen"] = today


class AccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        role = getattr(view, "access", None)
        if role is None:
            raise ImproperlyConfigured(f"{view.__module__}.{view.__name__} needs @access(...)")
        if can(request.user, role):
            if needs_two_step(request.user) and not getattr(view, "before_two_step", False):
                return redirect("accounts:two-step")
            _keep_signed_in(request)
            return None
        if not request.user.is_authenticated:
            if request.headers.get("Accept") == "application/json":
                # Asked by upload.js, which cannot do anything with a sign-in page.
                return JsonResponse({"error": "You are signed out. Sign in again."}, status=401)
            # A form sent after being signed out: go back to its page, not to the form's address.
            back = request.get_full_path() if request.method == "GET" else "/"
            return redirect(f"{resolve_url(settings.LOGIN_URL)}?{urlencode({'next': back})}")
        raise PermissionDenied
