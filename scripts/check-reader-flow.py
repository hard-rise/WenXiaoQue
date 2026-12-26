"""Read-only evidence for one real reader and one published weekly issue.

No credentials, tokens, subscriptions, or outgoing messages are created here.
SMTP acceptance is reported separately from the user's receipt confirmation.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--issue-id", type=int, required=True)
    args = parser.parse_args()
    import django

    django.setup()
    from accounts.models import User
    from core.models import Delivery, Issue, Subscription
    from django.conf import settings
    from django.db import connection
    from django.utils import timezone

    connection.cursor().execute("START TRANSACTION READ ONLY")
    try:
        user = User.objects.filter(email=args.email.strip().lower()).first()
        issue = Issue.objects.filter(pk=args.issue_id).first()
        subscription = (
            Subscription.objects.filter(user=user, topic=issue.topic, active=True).first()
            if user and issue
            else None
        )
        delivery = (
            Delivery.objects.filter(user=user, issue=issue).first() if user and issue else None
        )
        checks = {
            "reader_exists": user is not None,
            "ordinary_reader": bool(user and not user.is_staff),
            "email_verified": bool(user and user.email_verified),
            "mail_enabled": bool(user and user.mail_enabled),
            "topic_subscribed": subscription is not None,
            "issue_published": bool(issue and issue.status == "published"),
            "issue_has_content": bool(issue and issue.body.strip() and issue.items.exists()),
            "subscribed_before_publication": bool(
                subscription
                and issue.published_at
                and subscription.created_at <= issue.published_at
            ),
            "smtp_accepted": bool(delivery and delivery.status == "sent"),
            "single_delivery_attempt": bool(delivery and delivery.attempts == 1),
        }
        report = {
            "checked_at": timezone.now().isoformat(),
            "recipient": args.email.strip().lower(),
            "issue_id": args.issue_id,
            "issue_title": issue.title if issue else None,
            "reading_url": f"{settings.PUBLIC_BASE_URL}/issues/{args.issue_id}",
            "checks": checks,
            "delivery": (
                {
                    "id": delivery.pk,
                    "status": delivery.status,
                    "attempts": delivery.attempts,
                    "smtp_accepted_at": delivery.sent_at.isoformat() if delivery.sent_at else None,
                    "error": delivery.error,
                }
                if delivery
                else None
            ),
            "receipt_confirmation": "Requires the reader to confirm actual inbox receipt.",
        }
    finally:
        connection.rollback()
        connection.close()
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
