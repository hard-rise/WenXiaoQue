from pathlib import Path

from django.core.management.base import BaseCommand

from core.services.collection import import_history


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("path")

    def handle(self, *args, **options):
        self.stdout.write(str(import_history(Path(options["path"]))))
