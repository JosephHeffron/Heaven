from importlib import import_module
from importlib.util import find_spec

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from config import project
from core.access import ADMIN, MEMBER

PASSWORD = "demo only password"  # noqa: S105 - refuses to run on a live app


class Command(BaseCommand):
    help = "Fills an empty development database with made-up people and content."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not settings.TESTING:
            raise CommandError("This is for your own machine only. Set DEBUG=1 there.")
        if User.objects.exists():
            raise CommandError("There are people in this database already. Use an empty one.")
        people = {
            name: User.objects.create_user(
                f"{name.lower()}@example.com", PASSWORD, name=name, role=r
            )
            for name, r in [("Ola", ADMIN), ("Alice", MEMBER), ("Bob", MEMBER)]
        }
        # An app of yours joins in by having a demo.py with `fill(people)`.
        for app in project.APPS:
            if find_spec(f"{app}.demo"):
                import_module(f"{app}.demo").fill(people)
        self.stdout.write(f"Sign in as ola@, alice@ or bob@example.com: {PASSWORD}")
