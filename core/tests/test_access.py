"""The rule that matters most: no page is open by accident."""

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import URLPattern, get_resolver, reverse

from accounts import people
from accounts.models import User
from core.access import ADMIN, MEMBER, RANK, AccessMiddleware
from core.tests.base import AppTest


def every_view(patterns=None):
    for entry in get_resolver().url_patterns if patterns is None else patterns:
        if isinstance(entry, URLPattern):
            yield entry
        else:
            yield from every_view(entry.url_patterns)


class AccessTests(AppTest):
    def test_every_view_says_who_may_see_it(self):
        missing = [str(p.pattern) for p in every_view() if not hasattr(p.callback, "access")]
        self.assertEqual(missing, [])

    def test_a_view_that_does_not_say_is_refused(self):
        request = RequestFactory().get("/")
        request.user = User(role=ADMIN)
        with self.assertRaises(ImproperlyConfigured):
            AccessMiddleware(None).process_view(request, lambda r: HttpResponse(), (), {})

    def test_every_view_refuses_everybody_below_its_role(self):
        """Asks the middleware about each view, as each kind of person."""
        from django.contrib.auth.models import AnonymousUser
        from django.core.exceptions import PermissionDenied

        middleware = AccessMiddleware(None)
        for pattern in every_view():
            needs = RANK[pattern.callback.access]
            people = [User(role=role, totp_secret="x") for role in (MEMBER, ADMIN)]
            for user in [AnonymousUser(), *people]:
                has = RANK[user.role] if user.is_authenticated else 0
                request = RequestFactory().get("/somewhere/")
                request.user = user
                request.session = {}
                with self.subTest(page=str(pattern.pattern), rank=has):
                    try:
                        answer = middleware.process_view(request, pattern.callback, (), {})
                    except PermissionDenied:
                        self.assertTrue(0 < has < needs)
                    else:
                        self.assertEqual(answer is None, has >= needs)

    def test_signing_in_leads_back_to_the_page_asked_for(self):
        answer = self.client.get(reverse("history") + "?page=2")
        self.assertRedirects(answer, "/account/sign-in/?next=%2Fhistory%2F%3Fpage%3D2")

    def test_a_shut_out_person_is_out_at_once(self):
        user = self.as_(self.person())
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, 200)
        user.is_active = False
        user.save()
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, 302)

    def test_old_sessions_stay_dead_when_somebody_is_let_back_in(self):
        user, admin = self.person(), self.person(ADMIN)
        old = self.client_class()
        old.force_login(user)
        people.set_active(user, False, admin)
        self.assertEqual(old.get("/").status_code, 302)
        people.set_active(user, True, admin)
        self.assertEqual(old.get("/").status_code, 302)
