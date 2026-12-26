from copy import deepcopy

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Source, Topic
from core.services.topic_catalog import LEGACY_TOPICS, SOURCES, TOPICS


class Command(BaseCommand):
    help = "Prepare five topics and disabled sources; preserve editorial overrides."

    @transaction.atomic
    def handle(self, *args, **options):
        topics = {}
        for spec in TOPICS:
            defaults = deepcopy({k: v for k, v in spec.items() if k != "slug"})
            topic, created = Topic.objects.get_or_create(slug=spec["slug"], defaults=defaults)
            legacy = LEGACY_TOPICS.get(topic.slug)
            if not created and legacy and topic.config == legacy["config"]:
                topic.config = defaults["config"]
                for field in ("name", "description"):
                    if getattr(topic, field) == legacy[field]:
                        setattr(topic, field, defaults[field])
                topic.version += 1
                topic.save()
            topics[topic.slug] = topic
        for index, (name, url, kind, extract, slugs) in enumerate(SOURCES):
            source, created = Source.objects.get_or_create(
                url=url,
                defaults={"name": name, "kind": kind, "extract_full": extract, "enabled": False},
            )
            assigned = set(source.topics.values_list("slug", flat=True))
            old_routing = {"ai-industry", "ai-math"} if index < 3 else {"ai-math"}
            if created or (index < 4 and assigned == old_routing):
                source.topics.set([topics[slug] for slug in slugs])
        self.stdout.write("Five topics prepared. New feeds stay disabled until explicitly probed.")
