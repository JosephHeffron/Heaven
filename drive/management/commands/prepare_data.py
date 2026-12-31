from django.conf import settings
from django.core.management.base import BaseCommand

from drive import storage


class Command(BaseCommand):
    help = "Makes the data folder ready, once. Run it with the disk mounted."
    requires_system_checks = []

    def handle(self, *args, **options):
        storage.prepare(settings.DATA_DIR)
        self.stdout.write(f"{settings.DATA_DIR} is ready.")
