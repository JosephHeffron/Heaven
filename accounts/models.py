import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from config import project
from core.access import ADMIN, MEMBER


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **fields):
        user = self.model(email=self.normalize_email(email), **fields)
        user.set_password(password)
        user.save()
        return user

    def get_by_natural_key(self, email):
        return self.get(email__iexact=email)


class User(AbstractBaseUser):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=80)
    role = models.CharField(
        max_length=10, default=MEMBER, choices=[(r, r) for r in (MEMBER, ADMIN)]
    )
    is_active = models.BooleanField(default=True)
    # Raised when somebody is shut out. See _get_session_auth_hash.
    sign_ins = models.PositiveIntegerField(default=0, editable=False)
    joined = models.DateTimeField(default=timezone.now)
    # Two-step sign-in. See accounts/two_step.py, the only place that reads these.
    totp_secret = models.CharField(max_length=64, blank=True, editable=False)
    totp_step = models.BigIntegerField(default=0, editable=False)
    recovery = models.JSONField(default=list, editable=False)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            # One account however the address is capitalized.
            models.UniqueConstraint(Lower("email"), name="one_account_per_email"),
        ]

    def __str__(self):
        return self.name

    @property
    def role_name(self):
        return project.ROLES[self.role]

    @property
    def two_step(self):
        return bool(self.totp_secret)

    @property
    def is_admin(self):
        return self.role == ADMIN

    def _get_session_auth_hash(self, secret=None):
        """Every session holds this. Raising `sign_ins` ends them all, for good."""
        return salted_hmac(
            "heaven.accounts.session",
            f"{self.password}:{self.sign_ins}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()


class InviteManager(models.Manager):
    def make(self, *, email, role, by) -> str:
        """Returns the address to pass on. Only a hash is kept, so it cannot be looked up later."""
        token = secrets.token_urlsafe(32)
        self.filter(email__iexact=email, used_at=None).delete()
        self.create(email=email, role=role, by=by, token_hash=_hash(token))
        return reverse("accounts:join", args=[token])

    def find(self, token):
        since = timezone.now() - Invite.LASTS
        return self.filter(token_hash=_hash(token), used_at=None, made_at__gt=since).first()


class Invite(models.Model):
    LASTS = timedelta(days=7)

    email = models.EmailField()
    role = models.CharField(max_length=10)
    by = models.ForeignKey(User, models.SET_NULL, null=True, related_name="+")
    made_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True)
    token_hash = models.CharField(max_length=64, unique=True)
    objects = InviteManager()

    class Meta:
        ordering = ["-made_at"]

    def __str__(self):
        return self.email

    @property
    def role_name(self):
        return project.ROLES[self.role]

    @property
    def expired(self):
        return self.made_at < timezone.now() - self.LASTS


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()
