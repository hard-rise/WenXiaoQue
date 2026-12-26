from accounts.mail_policy import outbound_recipient_error
from django.conf import settings
from django.core import signing
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from core.models import Delivery, Issue, Subscription


def deliver_issue(issue_id):
    issue = Issue.objects.get(pk=issue_id, status="published")
    # Recipients are frozen by publish_issue; late subscribers never receive old issues.
    counts = {"sent": 0, "simulated": 0, "skipped": 0, "unknown": 0}
    for pk in Delivery.objects.filter(issue=issue, status="pending").values_list("pk", flat=True):
        with transaction.atomic():
            delivery = Delivery.objects.select_for_update().select_related("user").get(pk=pk)
            if delivery.status != "pending":
                continue
            sub = Subscription.objects.filter(
                user=delivery.user, topic=issue.topic, active=True
            ).first()
            if (
                not sub
                or not delivery.user.is_active
                or not delivery.user.email_verified
                or not delivery.user.mail_enabled
            ):
                delivery.status = "skipped"
                delivery.save()
                counts["skipped"] += 1
                continue
            recipient_error = outbound_recipient_error(delivery.user.email)
            if recipient_error:
                delivery.status = "skipped"
                delivery.error = recipient_error
                delivery.save()
                counts["skipped"] += 1
                continue
            delivery.status = "sending"
            delivery.attempts += 1
            delivery.save()
        token = signing.dumps({"id": sub.pk, "key": str(sub.unsubscribe_key)}, salt="unsubscribe")
        url = f"{settings.PUBLIC_BASE_URL}/unsubscribe#token={token}"
        message = EmailMessage(
            issue.title,
            issue.body + f"\n\n阅读周刊：{settings.PUBLIC_BASE_URL}/issues/{issue.pk}\n退订：{url}",
            settings.DEFAULT_FROM_EMAIL,
            [delivery.user.email],
            headers={"Message-ID": f"<{delivery.message_id}@wenxiaoque.local>"},
        )
        try:
            count = message.send(fail_silently=False)
            if count != 1:
                raise RuntimeError("mail_not_accepted")
            delivery.status = (
                "sent"
                if settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
                else "simulated"
            )
            if delivery.status == "sent":
                delivery.sent_at = timezone.now()
        except Exception as exc:
            # SMTP may have accepted DATA before a disconnect. Never blindly resend.
            delivery.status = "unknown"
            delivery.error = type(exc).__name__
        delivery.save()
        counts[delivery.status] += 1
    return counts
