"""Uploading over HTTP, and everything that can go wrong on the way."""

import io
import json
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from accounts import people
from drive import actions, names, storage
from drive.models import Item, Upload
from drive.tests.base import DriveTest

DATA = bytes(range(256)) * 100
SIZE = len(DATA)


class HttpUploadTests(DriveTest):
    def setUp(self):
        super().setUp()
        self.as_(self.alice)

    def start(self, name="video.mov", size=SIZE, **more):
        form = {"area": "family", "folder": "", "name": name, "size": size, **more}
        return self.client.post("/uploads/", form)

    def piece(self, id, offset, data):
        return self.client.put(
            f"/uploads/{id}/?offset={offset}", data, content_type="application/octet-stream"
        )

    def finish(self, id, **form):
        return self.client.post(f"/uploads/{id}/finish/", form)

    def test_in_pieces_and_back_the_same(self):
        id = self.start().json()["id"]
        self.assertEqual(self.piece(id, 0, DATA[:10_000]).json(), {"received": 10_000})
        self.assertEqual(self.piece(id, 10_000, DATA[10_000:]).json(), {"received": len(DATA)})
        self.assertEqual(self.shared_names(), [])
        self.assertEqual(self.finish(id).json(), {"done": True, "name": "video.mov"})
        self.as_(self.bob)
        answer = self.got(Item.objects.get())
        self.assertEqual(b"".join(answer.streaming_content), DATA)

    def test_nobody_sees_one_that_is_not_complete(self):
        id = self.start().json()["id"]
        self.piece(id, 0, DATA[:100])
        answer = self.finish(id)
        self.assertEqual((answer.status_code, answer.json()["received"]), (409, 100))
        self.assertFalse(Item.objects.exists())
        self.assertNotContains(self.client.get("/family/"), "video.mov")
        self.assertEqual(self.client.get(f"/files/{id}/").status_code, 404)

    def test_a_broken_connection_costs_only_the_piece(self):
        upload = actions.start(self.alice, None, None, "video.mov", len(DATA))
        actions.write(upload, 0, 1000, io.BytesIO(DATA).read)
        upload.refresh_from_db()
        half = io.BytesIO(DATA[1000:1500])
        with self.assertRaises(actions.Refused):
            actions.write(upload, 1000, 5000, half.read)
        upload.refresh_from_db()
        self.assertEqual(upload.received, 1000)
        actions.write(upload, 1000, len(DATA) - 1000, io.BytesIO(DATA[1000:]).read)
        self.assertEqual(self.bytes_of(actions.finish(upload)), DATA)

    def test_a_piece_whose_answer_was_lost_is_not_added_twice(self):
        id = self.start().json()["id"]
        self.piece(id, 0, DATA[:1000])
        again = self.piece(id, 0, DATA[:1000])
        self.assertEqual((again.status_code, again.json()["received"]), (409, 1000))

    def test_finishing_again_after_a_lost_answer(self):
        id = self.start(size=0).json()["id"]
        self.assertEqual(self.finish(id).json(), self.finish(id).json())
        self.assertEqual(Item.objects.count(), 1)

    def test_pieces_that_do_not_fit(self):
        id = self.start(size=10).json()["id"]
        for offset, data in [(0, b"x" * 11), (5, b"x" * 6), (0, b"")]:
            self.assertEqual(self.piece(id, offset, data).status_code, 400)
        with override_settings(CHUNK_BYTES=5):
            self.assertEqual(self.piece(id, 0, b"x" * 6).status_code, 400)
        self.assertEqual(self.piece(id, "-1", b"x").status_code, 400)

    def test_sizes_that_make_no_sense(self):
        for size in ("", "-5", "1e9", "\u0661", "9" * 30):
            self.assertEqual(self.start(size=size).status_code, 400)

    def test_somebody_elses_upload_is_not_there(self):
        id = self.start().json()["id"]
        for other in (self.bob, self.admin):
            self.as_(other)
            answers = [
                self.client.get(f"/uploads/{id}/"),
                self.piece(id, 0, DATA),
                self.finish(id),
                self.client.delete(f"/uploads/{id}/"),
            ]
            self.assertEqual({a.status_code for a in answers}, {404})
        self.assertEqual(Upload.objects.get().received, 0)

    def test_never_into_somebody_elses_folder(self):
        folder = actions.new_folder(self.bob, None, "Bob's", self.bob)
        for area in ("mine", "family", "other"):
            answer = self.start(area=area, folder=folder.pk)
            self.assertEqual(answer.status_code, 404)

    def test_a_name_that_is_taken(self):
        first = self.put("Tree.jpg", b"first")
        answer = self.start("tree.JPG", 3)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()["free"], "tree (2).JPG")
        id = self.start("tree.JPG", 3, keep_both="1").json()["id"]
        self.piece(id, 0, b"two")
        self.assertEqual(self.finish(id).json()["name"], "tree (2).JPG")
        self.assertEqual(self.bytes_of(first), b"first")

    def test_a_name_that_is_taken_meanwhile(self):
        id = self.start("image.jpg", 3).json()["id"]
        self.piece(id, 0, b"two")
        first = self.put("image.jpg", b"first", by=self.bob)
        self.assertEqual(self.finish(id).status_code, 409)
        self.assertEqual(self.finish(id, keep_both="1").json()["name"], "image (2).jpg")
        self.assertEqual(self.bytes_of(first), b"first")

    def test_too_big(self):
        with override_settings(MAX_FILE_BYTES=3 * 1024 * 1024):
            answer = self.start(size=3 * 1024 * 1024 + 1)
        self.assertContains(answer, "The most is 3 MB", status_code=413)

    def test_no_room_to_start(self):
        with mock.patch("drive.storage.free", return_value=settings.MIN_FREE_BYTES + 99):
            self.assertContains(self.start(size=100), "not enough space", status_code=507)
        self.assertFalse(Upload.objects.exists())

    def test_uploads_on_their_way_count_as_used(self):
        with mock.patch("drive.storage.free", return_value=settings.MIN_FREE_BYTES + 150):
            self.assertEqual(self.start("a", 100).status_code, 201)
            self.assertEqual(self.start("b", 100).status_code, 507)

    def test_the_disk_fills_up_half_way(self):
        before = self.put("before.txt", b"still here")
        id = self.start().json()["id"]
        self.piece(id, 0, DATA[:1000])
        with mock.patch("drive.storage.free", return_value=settings.MIN_FREE_BYTES):
            self.assertEqual(self.piece(id, 1000, DATA[1000:]).status_code, 507)
        with (
            mock.patch("drive.storage.need_room"),
            mock.patch("drive.storage.locked", side_effect=OSError(28, "No space left on device")),
        ):
            self.assertEqual(self.piece(id, 1000, DATA[1000:]).status_code, 507)
        self.assertEqual(self.bytes_of(before), b"still here")
        # And with room again it goes on where it was.
        self.piece(id, 1000, DATA[1000:])
        self.finish(id)
        self.assertEqual(self.bytes_of(Item.objects.get(pk=id)), DATA)

    def test_cancelling_leaves_nothing(self):
        id = self.start().json()["id"]
        self.piece(id, 0, DATA[:1000])
        self.client.delete(f"/uploads/{id}/")
        self.assertEqual(list((settings.DATA_DIR / "partial").iterdir()), [])
        self.assertFalse(Upload.objects.exists())

    def test_somebody_disabled_cannot_go_on(self):
        id = self.start().json()["id"]
        people.set_active(self.alice, False, self.admin)
        answer = self.client.put(
            f"/uploads/{id}/?offset=0", DATA, headers={"Accept": "application/json"}
        )
        self.assertEqual(answer.status_code, 401)

    def test_bad_names(self):
        for name in ("../up.txt", "a/b", "a\\b", "..", " ", "a\0b", "a\nb", "a\u202eb", "x" * 201):
            self.assertEqual(self.start(name, 1).status_code, 400, repr(name))

    def test_a_forged_request_is_refused(self):
        strict = self.client_class(enforce_csrf_checks=True)
        strict.force_login(self.alice)
        form = {"area": "family", "name": "a", "size": 1}
        self.assertEqual(strict.post("/uploads/", form).status_code, 403)
        id = self.start().json()["id"]
        self.assertEqual(strict.put(f"/uploads/{id}/?offset=0", b"x").status_code, 403)
        self.assertEqual(strict.delete(f"/uploads/{id}/").status_code, 403)


class KeepingTests(DriveTest):
    def test_kept_under_a_generated_name(self):
        item = self.put("passwd.php")
        self.assertRegex(storage.file_path(item.pk).name, r"^[0-9a-f]{32}$")

    def test_when_writing_it_down_fails_nothing_is_published(self):
        upload = actions.start(self.alice, None, None, "a", 1)
        actions.write(upload, 0, 1, io.BytesIO(b"x").read)
        with mock.patch("drive.storage.sync_folder", side_effect=OSError(5, "I/O error")):
            with self.assertRaises(OSError):
                actions.finish(upload)
        self.assertFalse(Item.objects.exists())
        self.assertTrue(storage.partial_path(upload.pk).exists())
        self.assertEqual(self.bytes_of(actions.finish(upload)), b"x")

    def test_the_power_goes_between_moving_and_writing_down(self):
        upload = actions.start(self.alice, None, None, "a", 1)
        actions.write(upload, 0, 1, io.BytesIO(b"x").read)
        storage.partial_path(upload.pk).rename(storage.file_path(upload.pk))
        self.assertEqual(self.bytes_of(actions.finish(upload)), b"x")

    def test_one_that_is_being_written_cannot_be_finished(self):
        upload = actions.start(self.alice, None, None, "a", 0)
        with storage.locked(storage.partial_path(upload.pk), alone=False):
            with self.assertRaises(actions.Refused) as caught:
                actions.finish(upload)
        self.assertEqual(caught.exception.status, 423)

    def test_old_uploads_are_cleared_away_and_new_ones_kept(self):
        for name in ("old", "new"):
            actions.start(self.alice, None, None, name, 5)
        Upload.objects.filter(name="old").update(touched_at=timezone.now() - timedelta(hours=25))
        done = self.put("done.txt")
        actions.drop_old_uploads(timezone.now())
        self.assertEqual(Upload.objects.get().name, "new")
        self.assertEqual(len(list((settings.DATA_DIR / "partial").iterdir())), 1)
        self.assertEqual(self.bytes_of(done), b"hello")

    def test_removing_a_folder_takes_uploads_on_their_way(self):
        folder = actions.new_folder(None, None, "F", self.alice)
        upload = actions.start(self.alice, None, folder, "a", 0)
        actions.remove_folder(folder, self.admin)
        with self.assertRaises(actions.Refused) as caught:
            actions.finish(upload)
        self.assertEqual(caught.exception.status, 404)
        self.assertFalse(Item.objects.exists())
        actions.drop_old_uploads(timezone.now() + timedelta(hours=2))
        self.assertEqual(list((settings.DATA_DIR / "partial").iterdir()), [])


class NameTests(SimpleTestCase):
    def test_numbers(self):
        for name, taken, wanted in [
            ("a.jpg", [], "a.jpg"),
            ("a.jpg", ["A.JPG"], "a (2).jpg"),
            ("a.jpg", ["a.jpg", "a (2).jpg"], "a (3).jpg"),
            ("README", ["readme"], "README (2)"),
            (".hidden", [".hidden"], ".hidden (2)"),
        ]:
            self.assertEqual(names.numbered(name, {names.key(t) for t in taken}), wanted)
        long = "x" * 196 + ".jpg"
        self.assertEqual(len(names.numbered(long, {long})), 200)

    def test_names_are_kept_as_they_are(self):
        for name in (
            "Été 👨‍👩‍👧.HEIC",
            "e\u0301.jpg",
            "Screenshot 9.41\u202fAM.png",
            "it's “it”.pdf",
        ):
            self.assertEqual(names.checked(name), name)
        self.assertEqual(names.key("E\u0301"), names.key("\u00e9"))

    def test_json_answers_are_json(self):
        json.dumps(actions.Taken("a", "b").more)
