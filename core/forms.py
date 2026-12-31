"""The page every form uses, so that a new one needs only a form class and a few words."""

from django import forms
from django.shortcuts import redirect, render, resolve_url
from django.views.decorators.debug import sensitive_post_parameters


@sensitive_post_parameters()
def form_page(request, form, *, title, button="Save", then, done=None, intro="", back=None):
    """Shows `form`. Once it is filled in properly, runs `done(form)` and goes to `then`.

    `done` defaults to `form.save()`. `then` is an address, an object with one, or a function of
    what `done` returned.
    """
    if request.method == "POST" and form.is_valid():
        result = done(form) if done else form.save()
        return redirect(then(result) if callable(then) else then)
    context = {
        "form": form,
        "title": title,
        "button": button,
        "intro": intro,
        "back": resolve_url(back) if back else None,
    }
    return render(request, "form.html", context, status=422 if form.is_bound else 200)


def confirm_page(request, *, title, button, done, then, back, intro=""):
    """Asks before something that cannot be undone. Runs `done()` once the button is pressed."""
    if request.method == "POST":
        done()
        return redirect(then)
    context = {
        "form": forms.Form(),
        "title": title,
        "button": button,
        "intro": intro,
        "back": resolve_url(back),
        "danger": True,
    }
    return render(request, "form.html", context)


class DateInput(forms.DateInput):
    """The browser's own date picker. Django's default is a plain text box."""

    input_type = "date"

    def __init__(self, **options):
        super().__init__(format="%Y-%m-%d", **options)
