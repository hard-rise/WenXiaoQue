from django.core.management.base import BaseCommand

from core.models import Issue
from core.services.presentation import index_issue


class Command(BaseCommand):
    help = "Rebuild derived reading indexes; never modify approved bodies or snapshots."

    def handle(self, *args, **options):
        count = 0
        for issue in Issue.objects.prefetch_related("items").iterator(chunk_size=100):
            index_issue(issue)
            count += 1
        self.stdout.write(f"Indexed {count} issues; approved text unchanged.")
