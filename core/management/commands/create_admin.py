from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from accounts.models import Invite, User
from core.access import ADMIN


class Command(BaseCommand):
    help = "Makes a link that lets the first admin join. Works again if the link is lost."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--address", default="http://localhost:8000", help="where the app runs")

    def handle(self, *args, **options):
        email = User.objects.normalize_email(options["email"])
        validate_email(email)
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError("Somebody with that email has an account already.")
        path = Invite.objects.make(email=email, role=ADMIN, by=None)
        self.stdout.write(f"Open this within 7 days:\n{options['address'].rstrip('/')}{path}")
