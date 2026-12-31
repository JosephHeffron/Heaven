"""Who sees and changes what. Every address is tried by somebody who may not."""

import uuid

from drive import actions
from drive.models import Folder, Item
from drive.tests.base import DriveTest


class SharedTests(DriveTest):
    def test_signing_in_opens_family_drive(self):
        self.as_(self.bob)
        self.assertContains(self.client.get("/"), "Shared with everyone in the family")

    def test_everybody_sees_and_downloads(self):
        item = self.put("tree.jpg", b"bytes")
        for person in (self.alice, self.bob, self.admin):
            self.as_(person)
            self.assertContains(self.client.get("/family/"), "tree.jpg")
            self.assertEqual(b"".join(self.got(item).streaming_content), b"bytes")

    def test_only_the_uploader_or_an_admin_changes_a_file(self):
        item = self.put("a.txt")
        self.as_(self.bob)
        self.assertNotContains(self.client.get("/family/"), "Move to Trash")
        for what in ("trash", "rename"):
            answer = self.client.post(f"/files/{item.pk}/{what}/", {"name": "b.txt"})
            self.assertEqual(answer.status_code, 403)
        self.assertEqual(self.shared_names(), ["a.txt"])
        for person, name in ((self.alice, "b.txt"), (self.admin, "c.txt")):
            self.as_(person)
            self.client.post(f"/files/{item.pk}/rename/", {"name": name})
            self.assertEqual(self.shared_names(), [name])

    def test_trash_and_back_by_the_same_people(self):
        for person in (self.alice, self.admin):
            item = self.put(f"{person.name}.txt")
            self.as_(person)
            self.client.post(f"/files/{item.pk}/trash/")
            self.assertEqual(self.got(item).status_code, 404)
            self.assertNotContains(self.client.get("/family/"), 'class="files"')
            self.as_(self.bob)
            self.assertNotContains(self.client.get("/trash/"), item.name)
            self.assertEqual(self.client.post(f"/files/{item.pk}/restore/").status_code, 404)
            self.as_(person)
            self.assertContains(self.client.get("/trash/"), item.name)
            self.client.post(f"/files/{item.pk}/restore/")
            self.assertEqual(self.shared_names(), [item.name])
            self.assertEqual(b"".join(self.got(item).streaming_content), b"hello")
            Item.objects.all().delete()

    def test_folders(self):
        self.as_(self.bob)
        self.client.post("/folders/new/family/", {"name": "Christmas"})
        folder = Folder.objects.get()
        self.assertEqual(self.client.post(f"/folders/{folder.pk}/remove/").status_code, 403)
        self.as_(self.alice)
        self.assertEqual(self.client.post(f"/folders/{folder.pk}/rename/").status_code, 403)
        item = self.put(folder=folder)
        self.as_(self.admin)
        page = self.client.post(f"/folders/{folder.pk}/remove/", follow=True)
        self.assertContains(page, "Only an empty folder")
        actions.trash(item, self.alice)
        self.client.post(f"/folders/{folder.pk}/remove/")
        self.assertFalse(Folder.objects.exists())
        item.refresh_from_db()
        actions.restore(item, self.alice)
        self.assertEqual(self.shared_names(), ["a.txt"])


class PrivateTests(DriveTest):
    def test_nobody_else_finds_a_private_file_not_even_an_admin(self):
        folder = actions.new_folder(self.alice, None, "Hidden folder", self.alice)
        item = self.private("hidden.jpg", folder=folder)
        gone = self.private("hidden-too.txt")
        actions.trash(gone, self.alice)
        for other in (self.bob, self.admin):
            self.as_(other)
            for path in (
                f"/files/{item.pk}/",
                f"/files/{item.pk}/preview/",
                f"/files/{item.pk}/rename/",
                f"/files/{item.pk}/share/",
                f"/files/{gone.pk}/",
                f"/mine/{folder.pk}/",
                f"/family/{folder.pk}/",
                f"/folders/new/mine/{folder.pk}/",
                f"/folders/{folder.pk}/rename/",
                f"/folders/{folder.pk}/remove/",
            ):
                with self.subTest(who=other.name, path=path):
                    self.assertEqual(self.client.get(path).status_code, 404)
                    if "rename" in path or "share" in path or "remove" in path or "new" in path:
                        answer = self.client.post(path, {"name": "x", "folder": ""})
                        self.assertEqual(answer.status_code, 404)
            for path in (f"/files/{item.pk}/trash/", f"/files/{gone.pk}/restore/"):
                self.assertEqual(self.client.post(path).status_code, 404)
            for path in ("/", "/mine/", "/trash/", "/family/?q=hidden", "/mine/?q=hidden"):
                page = self.client.get(path).content.decode()
                self.assertNotIn("hidden-too", page)
                self.assertNotIn("hidden.jpg", page)
                self.assertNotIn("Hidden folder", page)
        self.assertNotContains(self.client.get("/history/"), "hidden-too")

    def test_the_owner_finds_it(self):
        item = self.private("hidden.txt")
        self.as_(self.alice)
        self.assertContains(self.client.get("/mine/?q=HIDDEN"), "hidden.txt")
        self.assertContains(self.client.get("/mine/"), "Only you can see")
        self.assertEqual(self.got(item).status_code, 200)

    def test_sharing_says_who_will_see_it_and_keeps_the_private_one(self):
        item = self.private("recipe.txt", b"flour")
        self.put("recipe.txt", b"another", by=self.bob)
        self.as_(self.alice)
        path = f"/files/{item.pk}/share/"
        self.assertContains(self.client.get(path), "Everyone in the family will be able to see")
        self.assertEqual(self.shared_names(), ["recipe.txt"])
        taken = self.client.post(path, {"folder": "", "name": "recipe.txt"})
        self.assertContains(taken, 'value="recipe (2).txt"', status_code=422)
        self.client.post(path, {"folder": "", "name": "recipe (2).txt"})
        copy = Item.objects.get(name="recipe (2).txt")
        self.as_(self.bob)
        self.assertEqual(b"".join(self.got(copy).streaming_content), b"flour")
        self.assertEqual(self.got(item).status_code, 404)

    def test_sharing_never_into_a_private_folder(self):
        folder = actions.new_folder(self.bob, None, "Bob's", self.bob)
        item = self.private()
        self.as_(self.alice)
        answer = self.client.post(f"/files/{item.pk}/share/", {"folder": folder.pk, "name": "x"})
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(Item.objects.count(), 1)

    def test_a_copy_lives_on_its_own(self):
        item = self.private(data=b"same")
        copy = actions.share(item, None, "copy.txt", self.alice)
        actions.trash(item, self.alice)
        Item.objects.filter(pk=item.pk).update(trashed_at="2020-01-01T00:00Z")
        actions.empty_trash(item.trashed_at)
        self.assertFalse(Item.objects.filter(pk=item.pk).exists())
        self.assertEqual(self.bytes_of(copy), b"same")


class SignedOutTests(DriveTest):
    def test_nothing_without_signing_in(self):
        item, secret = self.put("tree.jpg"), self.private()
        folder = actions.new_folder(None, None, "F", self.alice)
        for path in (
            "/",
            "/family/",
            "/mine/",
            "/trash/",
            "/family/?q=tree",
            f"/family/{folder.pk}/",
            f"/files/{item.pk}/",
            f"/files/{item.pk}/preview/",
            f"/files/{secret.pk}/",
            f"/uploads/{uuid.uuid4()}/",
            "/account/people/",
        ):
            for method in ("get", "post", "put", "delete"):
                answer = getattr(self.client, method)(path)
                self.assertEqual(answer.status_code, 302, path)
                self.assertTrue(answer.headers["Location"].startswith("/account/sign-in/"))
