import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, email_verified=True)
        return self.create_user(email, password, **extra)


class User(AbstractUser):
    username = None
    member_topic = models.ForeignKey(
        "core.Topic", null=True, editable=False, on_delete=models.PROTECT, related_name="+"
    )

    @property
    def member_plan(self):
        if not self.is_member:
            return "free"
        return "single" if self.member_topic_id else "all"

    member_until = models.DateTimeField(null=True, editable=False)

    @property
    def is_member(self):
        return bool(self.is_active and self.email_verified and self.member_until and self.member_until > timezone.now())

    email = models.EmailField(unique=True)
    email_verified = models.BooleanField(default=False)
    mail_enabled = models.BooleanField(default=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        db_table = "users"

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class ActionToken(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    purpose = models.CharField(max_length=20)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "action_tokens"

    @classmethod
    def issue(cls, user, purpose):
        cls.objects.filter(user=user, purpose=purpose, used_at=None).update(used_at=timezone.now())
        raw = secrets.token_urlsafe(32)
        cls.objects.create(
            user=user,
            purpose=purpose,
            digest=hashlib.sha256(raw.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(hours=24 if purpose == "verify" else 1),
        )
        return raw


class RateBucket(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "auth_rate_buckets"


class CaptchaChallenge(models.Model):
    id = models.UUIDField(primary_key=True, default=__import__("uuid").uuid4, editable=False)
    session_digest = models.CharField(max_length=64, db_index=True)
    purpose = models.CharField(max_length=20)
    answer_digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "captcha_challenges"
