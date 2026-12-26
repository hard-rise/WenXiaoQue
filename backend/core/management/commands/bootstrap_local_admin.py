import secrets

from accounts.models import User
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a local-only admin; credentials are saved privately, never printed."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Use createsuperuser interactively in production.")
        email = "admin@wenxiaoque.local"
        existing = User.objects.filter(email=email)
        if existing.exists():
            existing.update(mail_enabled=False)
            self.stdout.write(
                "Local administrator already exists; mail disabled; password was not changed."
            )
            return
        password = secrets.token_urlsafe(24)
        destination = settings.RUNTIME_ROOT / "admin-login.txt"
        destination.parent.mkdir(parents=True, exist_ok=True)
        User.objects.create_superuser(email, password, mail_enabled=False)
        destination.write_text(
            f"Local development administrator\nEmail: {email}\nPassword: {password}\n"
            "Keep this file private. Production must use an independent account.\n",
            encoding="utf-8",
        )
        destination.chmod(0o600)
        self.stdout.write(f"Administrator created. Read credentials locally: {destination}")
