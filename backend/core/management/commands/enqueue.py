from django.core.management.base import BaseCommand, CommandError

from core.models import Topic
from core.services.jobs import enqueue


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("kind", choices=["collect", "analyze", "generate", "deliver"])
        parser.add_argument("--topic")
        parser.add_argument("--issue", type=int)
        parser.add_argument("--week-start", help="已结束自然周的星期一，例如 2026-10-05")
        parser.add_argument("--replace-draft", action="store_true", help="明确重建未发布草稿")

    def handle(self, *args, **options):
        topic = Topic.objects.get(slug=options["topic"]) if options["topic"] else None
        if options["kind"] == "generate" and not topic:
            raise ValueError("topic required")
        if options["kind"] == "deliver" and not options["issue"]:
            raise ValueError("issue required")
        params = {"issue_id": options["issue"]} if options["issue"] else {}
        if options["week_start"]:
            if options["kind"] not in {"analyze", "generate"}:
                raise CommandError("只有分析或生成周刊任务可以指定周期。")
            params["week_start"] = options["week_start"]
        if options["replace_draft"]:
            if options["kind"] != "generate":
                raise CommandError("只有生成周刊任务可以重建草稿。")
            params["replace_draft"] = True
        try:
            row = enqueue(options["kind"], topic=topic, params=params)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Queued {row.pk}")
