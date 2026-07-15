from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models

from .tenancy import TenantModel, get_current_account


class Account(models.Model):
    """A builder company — the tenant boundary for everything."""

    name = models.CharField(max_length=200)
    timezone = models.CharField(max_length=64, default="America/New_York")
    twilio_number = models.CharField(max_length=20, blank=True)  # wired in Phase 4
    settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class UserManager(DjangoUserManager):
    """Email-as-username manager."""

    def _create_user_object(self, username, email, password, **extra_fields):
        # Django's manager insists on a username arg; we key on email.
        email = self.normalize_email(email or username)
        return self.model(email=email, **extra_fields)

    def create_user(self, username=None, email=None, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self._create_user_object(username, email, password, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username=None, email=None, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        user = self._create_user_object(username, email, password, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        return self.get(email__iexact=username)


class User(AbstractUser):
    """App user. Tenant users belong to an Account; internal DrawDay admins
    are staff users with account=None operating cross-tenant."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        OFFICE_MANAGER = "office_manager", "Office manager"

    username = None
    email = models.EmailField(unique=True)
    account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.CASCADE, related_name="users"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OFFICE_MANAGER)
    name = models.CharField(max_length=200, blank=True)
    first_name = None
    last_name = None

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.name or self.email

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name.split(" ")[0] if self.name else self.email


class AuditLog(TenantModel):
    """Account-scoped trail of who did what. Bookkeepers need to trust the
    system; banks occasionally ask."""

    actor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries"
    )
    actor_label = models.CharField(max_length=200)  # survives user deletion; "system" for jobs
    verb = models.CharField(max_length=100)  # e.g. "job.created", "sov.line_reallocated"
    target_type = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["account", "-created_at"])]

    def __str__(self):
        return f"{self.actor_label} {self.verb}"


def audit(verb, *, actor=None, target=None, detail=None, account=None):
    """Convenience writer used by views/services.

    Called inside a tenant context normally; `account` may be passed
    explicitly from cross-tenant (admin/system) code paths.
    """
    entry = AuditLog(
        account=account or get_current_account(),
        actor=actor if (actor is not None and actor.is_authenticated) else None,
        actor_label=(str(actor) if actor is not None and actor.is_authenticated else "system"),
        verb=verb,
        detail=detail or {},
    )
    if target is not None:
        entry.target_type = target.__class__.__name__
        entry.target_id = str(target.pk)
    entry.save()
    return entry
