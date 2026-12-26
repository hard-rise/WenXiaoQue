import smtplib

from accounts.mail_policy import outbound_recipient_error
from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Verify SMTP configuration; --send-self sends exactly one test email to the sender."

    def add_arguments(self, parser):
        parser.add_argument("--send-self", action="store_true")

    def handle(self, *args, **options):
        if not all([settings.EMAIL_HOST, settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD]):
            raise CommandError("SMTP credentials incomplete. Fill EMAIL_HOST_PASSWORD locally.")
        if settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL:
            raise CommandError("TLS and SSL cannot both be enabled.")
        if options["send_self"] and outbound_recipient_error(
            settings.EMAIL_HOST_USER, backend="django.core.mail.backends.smtp.EmailBackend"
        ):
            raise CommandError("Self-test recipient must be a real mailbox, not a test address.")
        try:
            with get_connection("django.core.mail.backends.smtp.EmailBackend") as connection:
                if options["send_self"]:
                    EmailMessage(
                        "闻小鹊：邮箱连接测试",
                        "这是一封由你本地的闻小鹊项目发出的连接测试邮件。"
                        "\n收到后，即可确认该邮箱具备向自己发送邮件的能力。",
                        settings.DEFAULT_FROM_EMAIL,
                        [settings.EMAIL_HOST_USER],
                        connection=connection,
                    ).send(fail_silently=False)
                    self.stdout.write(
                        "SMTP accepted one self-addressed test email. Confirm receipt in your mailbox."
                    )
                else:
                    self.stdout.write("SMTP authentication succeeded; no message sent.")
        except (smtplib.SMTPException, OSError) as exc:
            raise CommandError(
                f"SMTP check failed: {type(exc).__name__}; no automatic retry."
            ) from None
