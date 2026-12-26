import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core.management.commands.backup_project import backup_models


class Command(BaseCommand):
    help = "Restore an encrypted logical backup into an EMPTY database, never overwrite data."

    def add_arguments(self, parser):
        parser.add_argument("backup")
        parser.add_argument("--key-file", required=True)
        parser.add_argument("--target", required=True)
        parser.add_argument("--allow-empty-primary", action="store_true")

    def handle(self, *args, **options):
        target = options["target"]
        original = connection.settings_dict["NAME"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,50}", target):
            raise CommandError("Invalid target database name.")
        if target == original and not options["allow_empty_primary"]:
            raise CommandError(
                "Primary restore requires --allow-empty-primary and an empty database."
            )
        raw = Fernet(Path(options["key_file"]).read_bytes().strip()).decrypt(
            Path(options["backup"]).read_bytes()
        )
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest = json.loads(z.read("manifest.json"))
            fixture = z.read("database.json")
            if (
                manifest["format"] != 1
                or hashlib.sha256(fixture).hexdigest() != manifest["fixtures_sha256"]
            ):
                raise CommandError("Backup manifest mismatch.")
            # Validate all archive paths and hashes before touching the database.
            for relative, digest in manifest["files"].items():
                path = Path(relative)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or not path.parts
                    or path.parts[0] not in ("raw", "issues")
                ):
                    raise CommandError("Unsafe archive path.")
                if hashlib.sha256(z.read("files/" + relative)).hexdigest() != digest:
                    raise CommandError("File checksum mismatch.")
            connection.close()
            connection.settings_dict["NAME"] = target
            try:
                if connection.introspection.table_names():
                    raise CommandError("Target is not empty; restore refused.")
                call_command("migrate", interactive=False, verbosity=0)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT app,name FROM django_migrations ORDER BY app,name")
                    if [list(x) for x in cursor.fetchall()] != manifest["migrations"]:
                        raise CommandError(
                            "Restore requires the same migration version as the backup."
                        )
                with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
                    fixture_path = Path(f.name)
                    f.write(fixture)
                try:
                    call_command("loaddata", str(fixture_path), verbosity=0)
                finally:
                    fixture_path.unlink(missing_ok=True)
                counts = {m._meta.label_lower: m.objects.count() for m in backup_models()}
                if counts != manifest["counts"]:
                    raise CommandError("Restored row counts differ from the manifest.")
                file_root = (
                    settings.RUNTIME_ROOT
                    if target == original
                    else settings.RUNTIME_ROOT / "restore-verification" / target
                )
                for relative in manifest["files"]:
                    out = (file_root / relative).resolve()
                    if not out.is_relative_to(file_root.resolve()):
                        raise CommandError("Path escapes restore root.")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(z.read("files/" + relative))
                from core.models import Delivery, Run

                Run.objects.filter(status__in=["queued", "running"]).update(
                    status="interrupted", active_key=None, error="restored_requires_review"
                )
                Delivery.objects.filter(status="sending").update(
                    status="unknown", error="restored_requires_review"
                )
                call_command("createcachetable", verbosity=0)
                report = {
                    "database": target,
                    "verified": True,
                    "counts": counts,
                    "files": len(manifest["files"]),
                    "note": "Sessions and action tokens excluded; scheduling must remain disabled until reviewed.",
                }
                report_path = settings.RUNTIME_ROOT / "restore-verification" / "report.json"
                report_path.parent.mkdir(parents=True, exist_ok=True)
                report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
                self.stdout.write(json.dumps(report, ensure_ascii=False))
            finally:
                connection.close()
                connection.settings_dict["NAME"] = original
