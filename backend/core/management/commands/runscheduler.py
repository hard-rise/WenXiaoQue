import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from core.services.jobs import schedule_tick


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        if not settings.SCHEDULER_ENABLED:
            raise CommandError("SCHEDULER_ENABLED=false; scheduler is intentionally disabled")
        while True:
            close_old_connections()
            ids = schedule_tick()
            if options["once"]:
                self.stdout.write(str(ids))
                return
            time.sleep(60)
