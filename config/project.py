"""What makes this app Heaven. Everything else reads its name, menu and roles from here."""

from core.access import ADMIN, MEMBER

NAME = "Heaven"
TAGLINE = "Private file sharing for our family."

# Django apps of your own, and where their pages are: (address, urls module).
APPS = ["drive"]
URLS = [("", "drive.urls")]
# The view that is the front page.
HOME = "drive.views.home"

# Two-step sign-in is needed from this role up, and offered to everybody. None: only offered.
# Not asked for while DEBUG is on.
TWO_STEP = ADMIN

# An admin can do everything a member can, but never sees anybody's private files.
ROLES = {MEMBER: "Family member", ADMIN: "Admin"}

# (label, page name, the least role that sees it, icon from core/templatetags/look.py)
NAV = [
    ("Family Drive", "drive:family", MEMBER, "people"),
    ("My Files", "drive:mine", MEMBER, "lock"),
    ("Trash", "drive:trash", MEMBER, "trash"),
]
