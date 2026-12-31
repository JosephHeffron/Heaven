from unittest import mock

from django.test import TestCase

from accounts.models import User
from config import project
from core.access import ADMIN, MEMBER

PASSWORD = "correct horse battery"


def setting(**values):
    """Changes config/project.py for one test: `with setting(SIGNUP="open"):`."""
    return mock.patch.multiple(project, **values)


class AppTest(TestCase):
    """`self.person()` makes somebody, `self.as_(someone)` signs them in."""

    made = 0

    def person(self, role=MEMBER, **fields):
        AppTest.made += 1
        name = f"person{AppTest.made}"
        given = {"email": f"{name}@example.com", "name": name, **fields}
        if role == ADMIN:
            # As if set up already. The tests of two-step sign-in itself give their own.
            given = {"totp_secret": "GEZDGNBVGY3TQOJQ", **given}
        return User.objects.create_user(password=PASSWORD, role=role, **given)

    def as_(self, user):
        self.client.force_login(user)
        return user
