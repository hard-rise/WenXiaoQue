import hashlib
import io
import json
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone


def backup_models():
    return [
        apps.get_model("accounts", "User"),
        apps.get_model("auth", "Group"),
        *apps.get_app_config("core").get_models(),
    ]


class Command(BaseCommand):
    help = "Encrypted logical backup for the small-course dataset; pause writers first."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True)
        parser.add_argument("--key-file", required=True)

    def handle(self, *args, **options):
        from core.models import Run

        if Run.objects.filter(status="running").exists():
            raise CommandError("Stop worker and wait for running jobs before backup.")
        key_path = Path(options["key_file"]).resolve()
        if not key_path.exists():
            key_path.parent.mkdir(parents=True, exist_ok=True)
            key_path.write_bytes(Fernet.generate_key())
            try:
                key_path.chmod(0o600)
            except OSError:
                pass
        cipher = Fernet(key_path.read_bytes().strip())
        buffer = io.StringIO()
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        with transaction.atomic():
            call_command(
                "dumpdata",
                "accounts.user",
                "auth.group",
                "core",
                natural_foreign=True,
                natural_primary=False,
                stdout=buffer,
            )
            counts = {m._meta.label_lower: m.objects.count() for m in backup_models()}
            with connection.cursor() as cursor:
                cursor.execute("SELECT app,name FROM django_migrations ORDER BY app,name")
                migrations = cursor.fetchall()
        fixture = buffer.getvalue().encode("utf-8")
        manifest = {
            "format": 1,
            "created_at": timezone.now().isoformat(),
            "counts": counts,
            "migrations": migrations,
            "fixtures_sha256": hashlib.sha256(fixture).hexdigest(),
            "files": {},
            "excluded": "sessions, verification/reset tokens, cache, mailbox files, secrets",
        }
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("database.json", fixture)
            for dirname in ("raw", "issues"):
                directory = settings.RUNTIME_ROOT / dirname
                if directory.exists():
                    for file in sorted(directory.rglob("*")):
                        if not file.is_file() or file.is_symlink():
                            continue
                        relative = file.relative_to(settings.RUNTIME_ROOT).as_posix()
                        data = file.read_bytes()
                        manifest["files"][relative] = hashlib.sha256(data).hexdigest()
                        z.writestr("files/" + relative, data)
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        target = Path(options["output"]).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise CommandError("Refuse to overwrite an existing backup.")
        target.write_bytes(cipher.encrypt(archive.getvalue()))
        self.stdout.write(
            f"Encrypted backup created: {target}; {sum(counts.values())} model records. Store the key separately."
        )
