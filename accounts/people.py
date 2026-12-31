"""Changes to who can do what. Each is refused when it would leave nobody in charge."""

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import transaction

from accounts.models import User
from core.access import ADMIN
from core.history import record


class PasswordLinks(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        # A link made before an account was disabled stays dead when it is enabled again.
        return super()._make_hash_value(user, timestamp) + str(user.sign_ins)


tokens = PasswordLinks()


class LastAdmin(Exception):
    pass


def _admins_besides(user):
    # In one transaction, which SQLite gives to one writer at a time, so two admins cannot
    # each remove the other at the same moment.
    admins = list(User.objects.filter(role=ADMIN, is_active=True).order_by("pk"))
    return [admin for admin in admins if admin.pk != user.pk]


@transaction.atomic
def set_role(user, role, by):
    others = _admins_besides(user)
    if role != ADMIN and not others:
        raise LastAdmin
    user.role = role
    user.save(update_fields=["role"])
    record(by, f"Made {user.role_name}", user)


@transaction.atomic
def set_active(user, active, by):
    if not active and not _admins_besides(user):
        raise LastAdmin
    user.is_active = active
    if not active:
        # Ends every session, so that letting them back in later does not bring old ones back.
        user.sign_ins += 1
    user.save(update_fields=["is_active", "sign_ins"])
    record(by, "Enabled account" if active else "Disabled account", user)
