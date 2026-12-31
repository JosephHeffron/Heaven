"""Folders and files. `owner` decides who sees them: nobody named means the whole family.

Start every query from `seen_by(user)`, so that what somebody may not see gives a 404.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.urls import reverse

from drive import names

PREVIEWS = {"jpg", "jpeg", "png", "gif", "webp"}


class Seen(models.QuerySet):
    def seen_by(self, user):
        """Shared, or their own. An admin is no exception."""
        return self.filter(Q(owner=None) | Q(owner=user))

    def of(self, owner):
        return self.filter(owner=owner)


class Folder(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, related_name="+")
    parent = models.ForeignKey("self", models.PROTECT, null=True, related_name="folders")
    name = models.CharField(max_length=names.MOST)
    key = models.CharField(max_length=names.MOST * 3, editable=False)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    made_at = models.DateTimeField(auto_now_add=True)

    objects = Seen.as_manager()

    class Meta:
        ordering = ["key"]
        constraints = [
            models.UniqueConstraint(
                Coalesce("parent", 0), Coalesce("owner", 0), "key", name="one_folder_per_name"
            )
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **options):
        self.key = names.key(self.name)
        super().save(*args, **options)

    def get_absolute_url(self):
        return place_url(self.owner_id, self)

    def may_rename(self, user):
        return self.owner_id == user.pk or (
            self.owner_id is None and (self.by_id == user.pk or user.is_admin)
        )

    def may_remove(self, user):
        return self.owner_id == user.pk or (self.owner_id is None and user.is_admin)


class Items(Seen):
    def there(self):
        return self.filter(trashed_at=None)

    def changeable_by(self, user):
        """Who may rename, trash and restore: the owner of a private file; for a shared one
        whoever uploaded it, and admins."""
        allowed = Q(owner=user) | Q(owner=None, by=user)
        if user.is_admin:
            allowed |= Q(owner=None)
        return self.filter(allowed)


class Item(models.Model):
    """A finished upload. Its bytes are in files/<id>."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, related_name="+")
    folder = models.ForeignKey(Folder, models.PROTECT, null=True, related_name="items")
    name = models.CharField(max_length=names.MOST)
    key = models.CharField(max_length=names.MOST * 3, editable=False)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    size = models.PositiveBigIntegerField()
    # Filled in by jobs.py a little later. Backups check it.
    sha256 = models.CharField(max_length=64, blank=True)
    # Set once a picture turns out not to be one we can show.
    no_preview = models.BooleanField(default=False)
    made_at = models.DateTimeField(auto_now_add=True)
    trashed_at = models.DateTimeField(null=True, db_index=True)
    trashed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, related_name="+"
    )

    objects = Items.as_manager()

    class Meta:
        ordering = ["key"]
        constraints = [
            # The last word on "never overwrite": two at the same moment cannot take one name.
            models.UniqueConstraint(
                Coalesce("folder", 0),
                Coalesce("owner", 0),
                "key",
                condition=Q(trashed_at=None),
                name="one_file_per_name",
            )
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **options):
        self.key = names.key(self.name)
        super().save(*args, **options)

    def may_change(self, user):
        return self.owner_id == user.pk or (
            self.owner_id is None and (self.by_id == user.pk or user.is_admin)
        )

    @property
    def ending(self):
        return self.name.rpartition(".")[2].lower() if "." in self.name else ""

    @property
    def dot_ending(self):
        """`.pdf`, as it was written. Empty for a name that has none, or one too long to be one."""
        stem, dot, ending = self.name.rpartition(".")
        return dot + ending if stem and ending and len(ending) <= 8 else ""

    @property
    def has_preview(self):
        return self.ending in PREVIEWS and not self.no_preview


class Upload(models.Model):
    """One on its way. Its bytes are in partial/<id>, and become the Item with the same id."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, null=True, related_name="+")
    # A folder removed meanwhile takes the upload with it.
    folder = models.ForeignKey(Folder, models.CASCADE, null=True, related_name="+")
    name = models.CharField(max_length=names.MOST)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    size = models.PositiveBigIntegerField()
    received = models.PositiveBigIntegerField(default=0)
    # Was told that the name is taken, and wants both.
    keep_both = models.BooleanField(default=False)
    touched_at = models.DateTimeField(auto_now=True, db_index=True)

    def __str__(self):
        return self.name


def place_url(owner_id, folder=None):
    area = "mine" if owner_id else "family"
    if folder is None:
        return reverse(f"drive:{area}")
    return reverse(f"drive:{area}-folder", args=[folder.pk])
