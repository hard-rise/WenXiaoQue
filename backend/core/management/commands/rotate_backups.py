import re
import shutil
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    help = "Create one encrypted daily backup, retain 7 daily and 4 weekly copies."

    def add_arguments(self, parser):
        parser.add_argument("--directory", required=True)
        parser.add_argument("--key-file", required=True)

    def handle(self, *args, **options):
        root = Path(options["directory"]).resolve()
        key = Path(options["key_file"]).resolve()
        if key.is_relative_to(root):
            raise CommandError("Keep the encryption key outside the backup directory.")
        root.mkdir(parents=True, exist_ok=True)
        now = timezone.localtime()
        daily = root / f"daily-{now:%Y%m%d}.enc"
        if not daily.exists():
            call_command("backup_project", output=str(daily), key_file=str(key))
        else:
            # Never prune based on a corrupt or differently encrypted existing backup.
            from cryptography.fernet import Fernet

            Fernet(key.read_bytes().strip()).decrypt(daily.read_bytes())
        year, week, _ = now.isocalendar()
        weekly = root / f"weekly-{year}-W{week:02d}.enc"
        if not weekly.exists():
            shutil.copy2(daily, weekly)
        removed = 0
        for pattern, count in ((r"daily-\d{8}\.enc", 7), (r"weekly-\d{4}-W\d{2}\.enc", 4)):
            entries = sorted(
                (
                    p
                    for p in root.iterdir()
                    if re.fullmatch(pattern, p.name)
                    and p.is_file()
                    and not p.is_symlink()
                    and p.resolve().parent == root
                ),
                key=lambda p: p.name,
                reverse=True,
            )
            for old in entries[count:]:
                old.unlink()
                removed += 1
        self.stdout.write(
            f"Backup rotation complete; removed {removed} expired managed copies. Offsite copy is still required."
        )
