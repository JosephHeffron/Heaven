"""Downloads, small pictures, lists, Trash on a timer, and backups."""

import io
import json
import shutil
import sqlite3
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from drive import actions, jobs, storage
from drive.models import Item
from drive.tests.base import DriveTest


def picture(kind="JPEG", size=(800, 600), **more):
    data = io.BytesIO()
    Image.new("RGB", size, "red").save(data, kind, **more)
    return data.getvalue()


class DownloadTests(DriveTest):
    def setUp(self):
        super().setUp()
        self.as_(self.bob)

    def test_always_saved_and_never_opened(self):
        for name in ("page.html", "drawing.svg", "photo.jpg", "app.js"):
            answer = self.got(self.put(name, b"<script>alert(1)</script>"))
            self.assertTrue(answer.headers["Content-Disposition"].startswith("attachment"))
            self.assertEqual(answer.headers["Content-Type"], "application/octet-stream")
            self.assertEqual(answer.headers["X-Content-Type-Options"], "nosniff")
            answer.close()

    def test_the_name_comes_back(self):
        answer = self.got(self.put('Été "1".jpg'))
        self.assertIn("%C3%89t%C3%A9%20%221%22.jpg", answer.headers["Content-Disposition"])
        answer.close()

    def test_a_download_goes_on_where_it_broke_off(self):
        item = self.put(data=b"0123456789")
        for asked, status, wanted in [
            ("bytes=4-", 206, b"456789"),
            ("bytes=2-4", 206, b"234"),
            ("bytes=0-99", 206, b"0123456789"),
            ("bytes=10-", 416, b""),
            ("bytes=5-2", 200, b"0123456789"),
            ("bytes=1-2,4-5", 200, b"0123456789"),
            ("junk", 200, b"0123456789"),
        ]:
            answer = self.got(item, Range=asked)
            self.assertEqual(answer.status_code, status, asked)
            self.assertEqual(b"".join(answer.streaming_content), wanted, asked)
            self.assertEqual(int(answer.headers["Content-Length"]), len(wanted), asked)
        changed = self.got(item, Range="bytes=4-", **{"If-Range": '"other"'})
        self.assertEqual(changed.status_code, 200)
        changed.close()


class PreviewTests(DriveTest):
    def setUp(self):
        super().setUp()
        self.as_(self.bob)

    def preview(self, item):
        return self.client.get(f"/files/{item.pk}/preview/")

    def test_a_small_new_picture_without_what_was_hidden_in_it(self):
        exif = Image.Exif()
        exif[0x010E] = "at our house"
        for kind, more in [("JPEG", {"exif": exif}), ("PNG", {}), ("GIF", {}), ("WEBP", {})]:
            item = self.put(f"a.{kind.lower()}", picture(kind, **more))
            answer = self.preview(item)
            self.assertEqual(answer.headers["Content-Type"], "image/jpeg")
            self.assertNotIn(b"our house", answer.content)
            self.assertLessEqual(max(Image.open(io.BytesIO(answer.content)).size), 320)

    def test_what_is_not_a_picture_has_none_and_still_downloads(self):
        for name, data in [
            ("fake.jpg", b"<script>"),
            ("drawing.png", b"<svg onload=alert(1)>"),
            ("tiff.jpg", picture("TIFF")),
            ("photo.heic", b"\0\0\0\x18ftypheic"),
        ]:
            item = self.put(name, data)
            self.assertEqual(self.preview(item).status_code, 404, name)
            self.assertNotContains(self.client.get("/family/"), f"{item.pk}/preview")
            self.assertEqual(b"".join(self.got(item).streaming_content), data)

    def test_a_picture_made_to_fill_the_memory(self):
        with mock.patch("drive.previews.MOST_PIXELS_OTHERS", 100):
            self.assertEqual(self.preview(self.put("big.png", picture("PNG"))).status_code, 404)


class ListTests(DriveTest):
    def names_in(self, address):
        return [item.name for item in self.client.get(address).context["items"]]

    def test_folders_come_first_and_follow_the_order(self):
        actions.new_folder(None, None, "B", self.alice)
        actions.new_folder(None, None, "A", self.bob)
        self.put("0.txt")
        self.as_(self.bob)
        for sort, wanted in (("", "AB"), ("-name", "BA"), ("by", "BA"), ("-size", "AB")):
            page = self.client.get("/family/", {"sort": sort})
            self.assertEqual("".join(one.name for one in page.context["folders"]), wanted, sort)

    def test_a_long_name_keeps_its_ending_and_download_is_one_press(self):
        item = self.put("x" * 180 + ".pdf")
        self.put("no ending")
        self.as_(self.bob)
        page = self.client.get("/family/")
        self.assertContains(page, '<span class="files__ending">.pdf</span>')
        self.assertContains(page, f"Download {item.name}</span></a>")
        self.assertNotContains(page, "Move to Trash")

    def test_no_match_offers_to_clear_the_search(self):
        self.as_(self.bob)
        page = self.client.get("/family/?q=zebra")
        self.assertContains(page, "Clear search", count=1)
        self.assertNotContains(page, "data-pick")

    def test_sorting(self):
        self.put("b.txt", b"1", by=self.bob)
        self.put("A.txt", b"333")
        self.put("c.txt", b"22")
        self.as_(self.bob)
        for sort, wanted in [
            ("", "Abc"),
            ("-name", "cbA"),
            ("size", "bcA"),
            ("-size", "Acb"),
            ("by", "Acb"),
            ("date", "bAc"),
            ("nonsense", "Abc"),
        ]:
            found = "".join(n[0] for n in self.names_in(f"/family/?sort={sort}"))
            self.assertEqual(found, wanted, sort)

    def test_search_looks_in_every_folder_and_says_where(self):
        folder = actions.new_folder(None, None, "Christmas", self.alice)
        inner = actions.new_folder(None, folder, "Tree 2026", self.alice)
        self.put("Oma's TREE.jpg", folder=inner)
        self.as_(self.bob)
        page = self.client.get("/family/?q=tree")
        self.assertContains(page, "In Christmas / Tree 2026")
        self.assertContains(page, 'Folder </span><span class="files__stem">Tree 2026')
        self.assertEqual(self.names_in("/family/?q=100%25"), [])

    def test_a_long_list_does_not_ask_the_database_for_each_row(self):
        self.as_(self.bob)
        self.client.get("/family/")
        for number in range(3):
            self.put(f"{number}.txt")
        with self.assertNumQueries(6):
            self.client.get("/family/")
        for number in range(3, 20):
            self.put(f"{number}.txt")
        with self.assertNumQueries(6):
            self.client.get("/family/")

    def test_folder_names(self):
        self.as_(self.alice)
        for name, status in [("Trips", 302), ("trips", 422), ("..", 422), ("a/b", 422), (" ", 422)]:
            answer = self.client.post("/folders/new/family/", {"name": name})
            self.assertEqual(answer.status_code, status, name)
        # The same name in a private place is no problem.
        self.assertEqual(self.client.post("/folders/new/mine/", {"name": "Trips"}).status_code, 302)

    def test_what_people_typed_is_only_text(self):
        self.put("<img src=x onerror=alert(1)>.txt")
        self.as_(self.bob)
        self.assertNotContains(self.client.get("/family/"), "<img src=x")


class TrashTests(DriveTest):
    def test_a_name_taken_meanwhile_keeps_both(self):
        old = self.put(data=b"old")
        actions.trash(old, self.alice)
        new = self.put(data=b"new")
        self.as_(self.alice)
        page = self.client.post(f"/files/{old.pk}/restore/", follow=True)
        self.assertContains(page, "a (2).txt")
        self.assertEqual((self.bytes_of(old), self.bytes_of(new)), (b"old", b"new"))
        self.assertEqual(self.shared_names(), ["a (2).txt", "a.txt"])

    def test_emptied_only_after_its_time(self):
        old, new, kept = self.put("old"), self.put("new"), self.put("kept")
        for item in (old, new):
            actions.trash(item, self.alice)
        late = timezone.now() - timedelta(days=31)
        Item.objects.filter(pk=old.pk).update(trashed_at=late)
        with override_settings(TRASH_DAYS=0):
            actions.empty_trash(timezone.now())
        with storage.nothing_is_deleted(wait=False):
            actions.empty_trash(timezone.now())
        self.assertEqual(Item.objects.count(), 3)
        jobs.every_minute(timezone.now())
        self.assertEqual({i.pk for i in Item.objects.all()}, {new.pk, kept.pk})
        self.assertFalse(storage.file_path(old.pk).exists())
        self.assertEqual(self.bytes_of(new), b"hello")


class BackupTests(DriveTest):
    """The copying of the database needs a real file, which these tests do not have, so that one
    step is stood in for here. tools/acceptance.cjs does the whole thing."""

    def setUp(self):
        super().setUp()
        self.to = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.to)
        copying = mock.patch("drive.management.commands.backup.copy_database", self.copy)
        copying.start()
        self.addCleanup(copying.stop)
        self.made = 0

    def copy(self, source, making):
        with sqlite3.connect(making / "heaven.sqlite3") as made:
            made.execute("CREATE TABLE drive_upload (id)")
        return [(i.pk.hex, i.size, i.sha256) for i in Item.objects.all()]

    def backup(self, **options):
        self.made += 1
        now = timezone.now() + timedelta(minutes=self.made)
        with mock.patch("drive.management.commands.backup.datetime", now=lambda zone: now):
            call_command("backup", self.to, stdout=mock.Mock(), **options)
        return sorted(self.to.glob("2*Z"))[-1]

    def restore(self, backup, to="new"):
        call_command("restore", backup, to=self.to / to, stdout=mock.Mock())
        return self.to / to

    def test_there_and_back(self):
        item = self.put(data=b"precious")
        jobs.fingerprint()
        new = self.restore(self.backup())
        self.assertEqual((new / "files" / item.pk.hex).read_bytes(), b"precious")
        self.assertTrue((new / ".heaven-data").exists())

    def test_it_never_restores_over_something(self):
        self.put()
        backup = self.backup()
        with self.assertRaises(CommandError):
            self.restore(backup, "files")
        with self.assertRaises(CommandError):
            self.restore(self.to, "new")

    def test_a_file_that_changed_on_the_disk_is_noticed(self):
        good, bad = self.put("good"), self.put("bad")
        jobs.fingerprint()
        storage.file_path(bad.pk).write_bytes(b"hellO")
        with self.assertRaisesMessage(CommandError, "1 files could not be copied"):
            self.backup()
        self.assertTrue((self.to / "files" / good.pk.hex).exists())
        self.assertFalse((self.to / "files" / bad.pk.hex).exists())

    def test_a_damaged_backup_is_not_restored(self):
        item = self.put()
        backup = self.backup()
        (self.to / "files" / item.pk.hex).write_bytes(b"HELLO")
        with self.assertRaises(CommandError):
            self.restore(backup)
        self.assertFalse((self.to / "new" / ".heaven-data").exists())

    def test_old_ones_go_and_files_still_needed_stay(self):
        old, kept = self.put("old"), self.put("kept")
        jobs.fingerprint()
        first = self.backup()
        Item.objects.filter(pk=old.pk).delete()
        second = self.backup()
        self.assertTrue((self.to / "files" / old.pk.hex).exists())
        self.backup(keep=2)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertEqual([p.name for p in (self.to / "files").iterdir()], [kept.pk.hex])
        self.assertEqual(len(json.loads((second / "files.json").read_text())["files"]), 1)

    def test_not_inside_the_data_itself(self):
        with self.assertRaises(CommandError):
            call_command("backup", settings.DATA_DIR / "backups")
