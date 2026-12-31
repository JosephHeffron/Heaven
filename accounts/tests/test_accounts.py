import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlsafe_base64_encode

from accounts import people
from accounts.models import Invite, User
from core.access import ADMIN, MEMBER
from core.models import Event
from core.tests.base import PASSWORD, AppTest

SIGN_IN = "/account/sign-in/"


class SignInTests(AppTest):
    def sign_in(self, email, password=PASSWORD, **more):
        return self.client.post(SIGN_IN, {"email": email, "password": password, **more})

    def signed_in(self):
        return get_user(self.client).is_authenticated

    def test_the_right_password_however_the_email_is_capitalized(self):
        self.person(email="ann@example.com")
        self.assertRedirects(self.sign_in("Ann@Example.com"), "/")
        self.assertTrue(self.signed_in())

    def test_a_wrong_password_and_an_unknown_email_look_the_same(self):
        self.person(email="ann@example.com")
        for email in ("ann@example.com", "nobody@example.com"):
            answer = self.sign_in(email, "wrong")
            self.assertContains(answer, "do not match", status_code=422)
        self.assertFalse(self.signed_in())

    def test_the_eleventh_try_is_refused_even_with_the_right_password(self):
        self.person(email="ann@example.com")
        for _ in range(10):
            self.sign_in("ann@example.com", "wrong")
        self.assertEqual(self.sign_in("ann@example.com").status_code, 429)
        self.assertFalse(self.signed_in())

    def test_somebody_shut_out_cannot_sign_in(self):
        self.person(email="ann@example.com", is_active=False)
        self.assertEqual(self.sign_in("ann@example.com").status_code, 422)

    def test_it_never_sends_people_to_another_site(self):
        self.person(email="ann@example.com")
        for bad in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            self.assertRedirects(self.sign_in("ann@example.com", next=bad), "/")
            self.client.logout()

    def test_signing_out_needs_a_button(self):
        self.as_(self.person())
        self.assertEqual(self.client.get("/account/sign-out/").status_code, 405)
        self.client.post("/account/sign-out/")
        self.assertFalse(self.signed_in())


class InviteTests(AppTest):
    def invite(self, role=MEMBER, email="new@example.com"):
        self.as_(self.person(ADMIN))
        page = self.client.post(reverse("accounts:people"), {"email": email, "role": role})
        self.client.logout()
        return re.search(r"http://testserver(/account/join/[^/]+/)", page.content.decode())[1]

    def join(self, path, **more):
        return self.client.post(path, {"name": "New", "password": PASSWORD, **more})

    def test_a_link_makes_one_account_with_the_invited_email_and_role(self):
        path = self.invite()
        # What is typed over the wire does not decide either of them.
        self.assertEqual(self.join(path, email="other@example.com", role=ADMIN).status_code, 302)
        user = User.objects.get(email="new@example.com")
        self.assertEqual(user.role, MEMBER)
        self.client.logout()
        self.assertEqual(self.join(path).status_code, 404)

    def test_the_link_itself_is_not_kept(self):
        token = self.invite().split("/")[-2]
        self.assertNotIn(token, str(Invite.objects.values()))

    def test_an_old_or_withdrawn_link_is_dead(self):
        path = self.invite()
        Invite.objects.update(made_at=timezone.now() - timedelta(days=8))
        self.assertEqual(self.client.get(path).status_code, 404)
        path = self.invite()
        self.as_(self.person(ADMIN))
        self.client.post(reverse("accounts:withdraw", args=[Invite.objects.get().pk]))
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_weak_passwords_are_refused_and_the_link_still_works(self):
        path = self.invite()
        self.assertEqual(self.join(path, password="short").status_code, 422)
        self.assertEqual(self.client.get(path).status_code, 200)

    def test_the_first_admin_comes_from_the_command(self):
        out = mock.Mock()
        call_command("create_admin", "first@example.com", stdout=out)
        path = re.search(r"/account/join/\S+", out.write.call_args[0][0])[0]
        self.join(path)
        self.assertEqual(User.objects.get().role, ADMIN)


class NoSignUpTests(AppTest):
    def test_there_is_no_way_to_make_an_account_without_a_link(self):
        for path in ("/account/sign-up/", "/account/join/", "/account/join/guess/"):
            answer = self.client.post(path, {"name": "Eve", "password": PASSWORD})
            self.assertEqual(answer.status_code, 404)
        self.assertFalse(User.objects.exists())


class PasswordTests(AppTest):
    def test_changing_it_needs_the_old_one_and_signs_out_other_devices(self):
        user = self.as_(self.person())
        other = self.client_class()
        other.force_login(user)
        form = {"current": "wrong", "password": "a brand new password"}
        self.assertEqual(self.client.post("/account/password/", form).status_code, 422)
        self.client.post("/account/password/", {**form, "current": PASSWORD})
        self.assertEqual(self.client.get("/account/").status_code, 200)
        self.assertEqual(other.get("/account/").status_code, 302)

    def test_an_admin_makes_a_link_that_works_once(self):
        user = self.person()
        self.as_(self.person(ADMIN))
        page = self.client.post(reverse("accounts:person", args=[user.pk]), {"action": "reset"})
        path = re.search(r"http://testserver(/account/reset/[^\"]+)", page.content.decode())[1]
        self.client.logout()
        self.assertRedirects(self.client.post(path, {"password": "a brand new password"}), SIGN_IN)
        user.refresh_from_db()
        self.assertTrue(user.check_password("a brand new password"))
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_a_dead_link_shows_the_way_to_sign_in(self):
        page = self.client.get("/account/join/nothing/")
        self.assertContains(page, 'href="/account/sign-in/"', status_code=404)

    def test_a_made_up_link_is_dead(self):
        for path in ("/account/reset/!!/x-y/", "/account/reset/OTk5/x-y/"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_without_email_it_says_to_ask_an_admin(self):
        self.assertContains(self.client.get("/account/forgot/"), "Ask an admin")


class PeopleTests(AppTest):
    def test_there_is_always_an_admin(self):
        admin = self.as_(self.person(ADMIN))
        page = reverse("accounts:person", args=[admin.pk])
        self.client.post(page, {"action": "role", "role": MEMBER})
        self.client.post(page, {"action": "stop"})
        admin.refresh_from_db()
        self.assertEqual((admin.role, admin.is_active), (ADMIN, True))

    def test_changes_are_written_down(self):
        admin, user = self.as_(self.person(ADMIN)), self.person()
        page = reverse("accounts:person", args=[user.pk])
        self.client.post(page, {"action": "role", "role": ADMIN})
        user.refresh_from_db()
        self.assertEqual(user.role, ADMIN)
        self.assertEqual(Event.objects.latest("pk").who, admin)

    def test_a_password_link_from_before_somebody_was_disabled_stays_dead(self):
        user, admin = self.person(), self.person(ADMIN)
        who = urlsafe_base64_encode(str(user.pk).encode())
        path = f"/account/reset/{who}/{people.tokens.make_token(user)}/"
        self.assertEqual(self.client.get(path).status_code, 200)
        people.set_active(user, False, admin)
        people.set_active(user, True, admin)
        self.assertEqual(self.client.get(path).status_code, 404)
