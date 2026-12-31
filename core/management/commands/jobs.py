import logging
import time
from importlib import import_module
from importlib.util import find_spec

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from config import project

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Runs beside the app: tidies up on a timer."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="one round, then stop")

    def handle(self, *args, once, **options):
        while True:
            # An app of yours joins in by having a jobs.py with `every_minute(now)`. It has to be
            # safe to run again: a round can be cut off half way.
            for app in project.APPS:
                if find_spec(f"{app}.jobs"):
                    self.run(app, lambda app=app: import_module(f"{app}.jobs").every_minute(now()))
            if once:
                return
            time.sleep(60)
            # The database may have been restarted meanwhile.
            close_old_connections()

    def run(self, name, work):
        try:
            work()
        except Exception:
            # One that fails must not stop the others. The next round tries it again.
            log.exception("The %s job failed", name)


def now():
    return timezone.now()
