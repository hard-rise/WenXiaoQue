from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

# These backends never deliver to an external recipient; keep local previews usable.
LOCAL_EMAIL_BACKENDS = {
    "django.core.mail.backends.console.EmailBackend",
    "django.core.mail.backends.filebased.EmailBackend",
    "django.core.mail.backends.locmem.EmailBackend",
    "django.core.mail.backends.dummy.EmailBackend",
}
TEST_DOMAINS = {
    "local",
    "localhost",
    "test",
    "invalid",
    "example",
    "example.com",
    "example.net",
    "example.org",
}


def outbound_recipient_error(email, *, backend=None):
    """Reject placeholder addresses before external delivery, without a DNS lookup."""
    address = email.strip()
    try:
        validate_email(address)
    except ValidationError:
        return "invalid_recipient_address"
    if (backend or settings.EMAIL_BACKEND) in LOCAL_EMAIL_BACKENDS:
        return None
    domain = address.rsplit("@", 1)[1].lower().rstrip(".")
    if (
        "." not in domain
        or domain.startswith("[")
        or any(domain == item or domain.endswith("." + item) for item in TEST_DOMAINS)
    ):
        return "non_public_recipient_domain"
    return None
