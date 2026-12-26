import signal
import threading

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from core.services.engagement import prune_view_receipts, view_day
from core.services.jobs import process_one


class Command(BaseCommand):
    help = "Process persistent jobs; --once handles at most one job."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        stopped = threading.Event()

        def stop(signum, frame):
            stopped.set()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        cleaned_day = None
        while not stopped.is_set():
            close_old_connections()
            if cleaned_day != view_day():
                prune_view_receipts()
                cleaned_day = view_day()
            done = process_one()
            if options["once"]:
                self.stdout.write("processed" if done else "idle")
                return
            if not done:
                stopped.wait(3)
