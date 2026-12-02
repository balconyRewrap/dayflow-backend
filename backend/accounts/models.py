import uuid

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models


class AccountManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        return self.get(email=email.strip().lower())

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email.strip().lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra_fields)


class Account(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = None
    email = models.EmailField(unique=True)
    timezone = models.CharField(max_length=64, default="UTC")
    rest_minutes = models.PositiveSmallIntegerField(default=10)
    use_history = models.BooleanField(default=True)
    history_cleared_at = models.DateTimeField(null=True, blank=True)
    provider_processing_acknowledged = models.BooleanField(default=False)
    reminders_enabled = models.BooleanField(default=False)
    reminder_minutes = models.PositiveSmallIntegerField(default=30)
    morning_reminder_time = models.TimeField(null=True, blank=True)
    planning_revision = models.PositiveBigIntegerField(default=0)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = AccountManager()
