import io
import shutil

from django.conf import settings

from core.access import ADMIN
from core.tests.base import AppTest
from drive import actions, storage
from drive.models import Item


class DriveTest(AppTest):
    """Alice, Bob and an admin. `put` uploads the way the app does, without the browser."""

    def setUp(self):
        for name in storage.FOLDERS:
            shutil.rmtree(settings.DATA_DIR / name, ignore_errors=True)
        storage.prepare(settings.DATA_DIR)
        self.alice, self.bob = self.person(name="Alice"), self.person(name="Bob")
        self.admin = self.person(ADMIN, name="Joe")

    def put(self, name="a.txt", data=b"hello", *, by=None, owner=None, folder=None, **more):
        upload = actions.start(by or self.alice, owner, folder, name, len(data), **more)
        if data:
            actions.write(upload, 0, len(data), io.BytesIO(data).read)
        return actions.finish(upload)

    def private(self, name="secret.txt", data=b"only mine", **more):
        return self.put(name, data, owner=self.alice, **more)

    def bytes_of(self, item):
        return storage.file_path(item.pk).read_bytes()

    def got(self, item, **headers):
        return self.client.get(f"/files/{item.pk}/", headers=headers)

    def shared_names(self):
        return sorted(Item.objects.there().of(None).values_list("name", flat=True))
