import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from apps.notify.services import run


class Command(BaseCommand):
    help = "Send due reminders once, or every minute with --forever (no Redis needed)."

    def add_arguments(self, parser):
        parser.add_argument("--forever", action="store_true")

    def handle(self, forever, **options):
        while True:
            try:
                sent = run()
            except DatabaseError as error:
                if not forever:
                    raise
                self.stderr.write(f"The database did not answer, trying again: {error}")
            else:
                if sent or not forever:
                    self.stdout.write(f"{sent} reminders sent")
            if not forever:
                return
            close_old_connections()
            time.sleep(60)
