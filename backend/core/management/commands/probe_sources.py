from django.core.management.base import BaseCommand, CommandError

from core.models import Source
from core.services.collection import collect_source
from core.services.topic_catalog import HELD_SOURCES


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--enable-successful", action="store_true")
        parser.add_argument("--source-id", type=int, action="append", default=[])

    def handle(self, *args, **options):
        if options["enable_successful"] and not options["source_id"]:
            raise CommandError(
                "Enabling requires explicit --source-id values; stopped feeds are not re-enabled in bulk."
            )
        sources = Source.objects.exclude(url__contains="history.invalid").order_by("id")
        if options["source_id"]:
            sources = sources.filter(pk__in=options["source_id"])
        for source in sources:
            try:
                report = collect_source(source, probe=True)
                if source.url in HELD_SOURCES:
                    report["held"] = "Full article unavailable; awaiting independent revalidation."
                elif options["enable_successful"] and report.get("usable", 0) > 0:
                    source.enabled = True
                    source.save(update_fields=["enabled", "updated_at"])
                self.stdout.write(f"{source.name}: {report}")
            except Exception as exc:
                source.last_error = type(exc).__name__
                source.save(update_fields=["last_error", "updated_at"])
                self.stdout.write(f"{source.name}: {type(exc).__name__}; not enabled")
