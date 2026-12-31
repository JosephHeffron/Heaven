import re
import time
from unittest import mock

from django.contrib.auth import get_user
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts import two_step
from core.access import ADMIN
from core.tests.base import PASSWORD, AppTest, setting

SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


def code(steps=0):
    return two_step.code_at(SECRET, int(time.time()) // 30 + steps)


class CodeTests(SimpleTestCase):
    def test_the_examples_in_the_standard(self):
        """RFC 6238, appendix B, cut to six digits."""
        for moment, wanted in [(59, "287082"), (1111111109, "081804"), (20000000000, "353130")]:
            self.assertEqual(two_step.code_at(SECRET, moment // 30), wanted)


class SignInTests(AppTest):
    def setUp(self):
        self.user = self.person()
        self.codes = two_step.turn_on(self.user, SECRET, 0)
        form = {"email": self.user.email, "password": PASSWORD, "next": "/account/"}
        self.assertRedirects(self.client.post("/account/sign-in/", form), "/account/code/")

    def signed_in(self):
        return get_user(self.client).is_authenticated

    def enter(self, given):
        return self.client.post("/account/code/", {"code": given})

    def test_the_password_alone_is_not_enough(self):
        self.assertFalse(self.signed_in())
        self.assertEqual(self.client.get("/account/").status_code, 302)

    def test_the_code_signs_in_and_goes_where_they_were_going(self):
        self.assertRedirects(self.enter(code()), "/account/")
        self.assertTrue(self.signed_in())

    def test_a_code_works_once(self):
        self.assertTrue(two_step.check(self.user, code()))
        self.assertEqual(self.enter(code()).status_code, 422)
        self.assertFalse(self.signed_in())

    def test_old_and_wrong_codes(self):
        for wrong in (code(-3), code(3), "000", "abcdef", "\u0661\u0662\u0663\u0664\u0665\u0666"):
            self.assertEqual(self.enter(wrong).status_code, 422)
        self.assertFalse(self.signed_in())

    def test_a_recovery_code_works_once(self):
        self.enter(self.codes[0].upper())
        self.assertTrue(self.signed_in())
        self.assertFalse(two_step.check(self.user, self.codes[0]))
        self.user.refresh_from_db()
        self.assertEqual(len(self.user.recovery), 7)
        self.assertNotIn(self.codes[1], str(self.user.recovery))

    def test_the_eleventh_try_is_refused_even_when_right(self):
        for _ in range(10):
            self.enter("000000")
        self.assertContains(self.enter(code()), "Too many tries", status_code=422)
        self.assertFalse(self.signed_in())

    def test_ten_minutes_later_or_with_a_new_password_it_starts_again(self):
        self.user.set_password("another good password")
        self.user.save()
        self.assertRedirects(self.enter(code()), "/account/sign-in/")
        form = {"email": self.user.email, "password": "another good password"}
        self.client.post("/account/sign-in/", form)
        with mock.patch("accounts.views.time.time", return_value=time.time() + 601):
            self.assertRedirects(self.enter(code()), "/account/sign-in/")
        self.assertFalse(self.signed_in())

    def test_nobody_starts_at_the_second_step(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/account/code/"), "/account/sign-in/")


class SetUpTests(AppTest):
    page = "/account/two-step/"

    def test_staff_can_do_nothing_until_it_is_on(self):
        with setting(TWO_STEP=ADMIN):
            self.as_(self.person(ADMIN, totp_secret=""))
            for path in ("/", "/history/", "/account/", "/account/people/"):
                self.assertRedirects(self.client.get(path), self.page, msg_prefix=path)
            page = self.client.get(self.page).content.decode()
            secret = re.search(r'id="secret">([A-Z2-7 ]+)<', page)[1].replace(" ", "")
            now = two_step.code_at(secret, int(time.time()) // 30)
            self.assertContains(self.client.post(self.page, {"code": now}), "recovery codes")
            self.assertEqual(self.client.get("/history/").status_code, 200)

    def test_members_may_leave_it_off(self):
        with setting(TWO_STEP=ADMIN):
            self.as_(self.person())
            self.assertEqual(self.client.get("/account/").status_code, 200)

    @override_settings(DEBUG=True)
    def test_it_is_not_asked_for_while_developing(self):
        with setting(TWO_STEP=ADMIN):
            self.as_(self.person(ADMIN, totp_secret=""))
            self.assertEqual(self.client.get("/history/").status_code, 200)

    def test_a_wrong_code_does_not_turn_it_on(self):
        user = self.as_(self.person())
        self.assertEqual(self.client.post(self.page, {"code": "000000"}).status_code, 422)
        user.refresh_from_db()
        self.assertFalse(user.two_step)

    def test_turning_it_off_needs_the_password(self):
        user = self.as_(self.person(totp_secret=SECRET))
        for password, on in [("wrong", True), (PASSWORD, False)]:
            self.client.post("/account/two-step/off/", {"password": password})
            user.refresh_from_db()
            self.assertEqual(user.two_step, on)

    def test_an_admin_or_the_server_can_turn_it_off_for_somebody(self):
        user = self.person(totp_secret=SECRET)
        self.as_(self.person(ADMIN))
        path = reverse("accounts:person", args=[user.pk])
        self.client.post(path, {"action": "two-step-off"})
        user.refresh_from_db()
        self.assertFalse(user.two_step)
        two_step.turn_on(user, SECRET, 0)
        call_command("two_step_off", user.email, stdout=mock.Mock())
        user.refresh_from_db()
        self.assertFalse(user.two_step)
