from django.core.management.base import BaseCommand, CommandError

from accounts import two_step
from accounts.models import User
from core.history import record


class Command(BaseCommand):
    help = "For an admin who lost both their phone and their recovery codes."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, email, **options):
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError("Nobody has that email.")
        two_step.turn_off(user)
        record(None, "Turned off two-step sign-in, from the server, for", user)
        self.stdout.write("Off. They sign in with their password and set it up again.")
