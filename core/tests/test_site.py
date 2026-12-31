import re
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse

from core import limits
from core.access import ADMIN, MEMBER
from core.history import record
from core.models import Attempt, Event
from core.tests.base import AppTest


class PageTests(AppTest):
    def test_the_front_page_opens_for_every_role(self):
        for role in (MEMBER, ADMIN):
            self.as_(self.person(role))
            self.assertEqual(self.client.get("/").status_code, 200)

    def test_health(self):
        self.assertEqual(self.client.get("/health/").content, b"ok")

    def test_health_fails_when_the_database_does(self):
        self.client.raise_request_exception = False
        with mock.patch("core.views.connection.cursor", side_effect=DatabaseError):
            self.assertEqual(self.client.get("/health/").status_code, 500)

    def test_a_missing_page_is_ours(self):
        self.assertContains(self.client.get("/no-such-page/"), "Nothing here", status_code=404)

    def test_pages_forbid_inline_scripts_and_framing(self):
        answer = self.client.get(reverse("accounts:sign-in"))
        policy = answer.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", policy)
        self.assertNotIn("unsafe-inline", policy)
        self.assertIn("frame-ancestors 'none'", policy)

    def test_the_admin_sees_what_happened(self):
        admin = self.as_(self.person(ADMIN))
        record(admin, "Did", "<b>something</b>")
        self.assertContains(self.client.get(reverse("history")), "&lt;b&gt;something")

    def test_the_history_page_does_not_ask_the_database_once_for_each_row(self):
        admin = self.as_(self.person(ADMIN))
        for number in range(20):
            Event.objects.create(who=self.person(), action="Did", about=number)
        record(admin, "Looked")
        with self.assertNumQueries(7):
            self.client.get(reverse("history"))

    def test_demo_fills_an_empty_database_once(self):
        call_command("demo", stdout=mock.Mock())
        with self.assertRaises(CommandError):
            call_command("demo")

    @override_settings(TESTING=False, DEBUG=False)
    def test_demo_refuses_a_live_app(self):
        with self.assertRaises(CommandError):
            call_command("demo")


class TemplateTests(SimpleTestCase):
    def test_no_page_has_anything_the_browser_would_block(self):
        """Inline scripts and styles work while developing, then fail once live."""
        bad = re.compile(r"<style|\sstyle=|\son[a-z]+=|javascript:|<script(?![^>]*\ssrc=)", re.I)
        pages = [p for p in settings.BASE_DIR.rglob("*.html") if ".venv" not in p.parts]
        self.assertTrue(pages)
        self.assertEqual([str(p) for p in pages if bad.search(p.read_text())], [])

    def test_no_page_trusts_what_people_typed(self):
        pages = [p for p in settings.BASE_DIR.rglob("*.html") if ".venv" not in p.parts]
        bad = re.compile(r"\|\s*safe\b|autoescape off")
        self.assertEqual([str(p) for p in pages if bad.search(p.read_text())], [])


class LimitTests(AppTest):
    def test_only_so_many(self):
        self.assertEqual([limits.allow("t", "Ann", 2, 5) for _ in range(3)], [True, True, False])
        self.assertTrue(limits.allow("t", "Bea", 2, 5))
        limits.forget("t", "ann ")
        self.assertTrue(limits.allow("t", "Ann", 2, 5))

    def test_nothing_personal_is_kept(self):
        limits.allow("t", "ann@example.com", 2, 5)
        self.assertNotIn("ann", Attempt.objects.get().key)

    def test_a_made_up_address_is_not_believed(self):
        request = RequestFactory().get(
            "/", headers={"X-Forwarded-For": "6.6.6.6, 9.9.9.9"}, REMOTE_ADDR="10.0.0.1"
        )
        with override_settings(BEHIND_PROXY=False):
            self.assertEqual(limits.address(request), "10.0.0.1")
        with override_settings(BEHIND_PROXY=True):
            self.assertEqual(limits.address(request), "9.9.9.9")


TEXT = """text/bg text/surface muted/bg muted/surface accent/bg accent/surface on-action/action
on-action/action-hover danger/bg danger/surface success/bg success/surface""".split()
EDGES = ["focus/bg", "focus/surface", "muted/bg"]


class ThemeTests(SimpleTestCase):
    def test_everything_is_readable(self):
        """Text needs 4.5 to 1 against what is behind it (WCAG AA), edges and focus 3 to 1."""
        css = re.sub(
            r"/\*.*?\*/", "", Path(settings.BASE_DIR, "static/theme.css").read_text(), flags=re.S
        )
        light, _, dark = css.partition("@media (prefers-color-scheme: dark)")
        colors = colors_in(light)
        for name, found in [("light", colors), ("dark", {**colors, **colors_in(dark)})]:
            for least, pairs in [(4.5, TEXT), (3, EDGES)]:
                for pair in pairs:
                    front, back = pair.split("/")
                    with self.subTest(theme=name, pair=pair):
                        self.assertGreaterEqual(contrast(found[front], found[back]), least)


def colors_in(css):
    return dict(re.findall(r"--color-([\w-]+):\s*(#[0-9a-f]{6})\s*;", css, re.I))


def contrast(a, b):
    def light(color):
        parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    low, high = sorted([light(a), light(b)])
    return (high + 0.05) / (low + 0.05)
