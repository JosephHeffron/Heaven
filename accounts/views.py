import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.utils.http import urlsafe_base64_encode as encode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts import forms, people, two_step
from accounts.models import Invite, User
from accounts.people import tokens
from config import project
from core import limits
from core.access import ADMIN, MEMBER, PUBLIC, access, before_two_step, needs_two_step
from core.forms import form_page
from core.history import record
from core.paging import page_of


def _after(request):
    """Where to go once signed in. Never to another site."""
    after = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(after, {request.get_host()}, request.is_secure()):
        return after
    return resolve_url(settings.LOGIN_REDIRECT_URL)


@access(PUBLIC)
@never_cache
def sign_in(request):
    after = _after(request)
    if request.user.is_authenticated:
        return redirect(after)
    form = forms.SignInForm(request.POST or None)
    status = 200
    if request.method == "POST":
        status = 422
        if form.is_valid():
            email, here = form.cleaned_data["email"], limits.address(request)
            # Counted by address and by account: one machine trying many, or many trying one.
            here_ok = limits.allow("sign-in", here, 60, 15)
            if not limits.allow("account", email, 10, 15) or not here_ok:
                form.add_error(None, "Too many tries. Wait 15 minutes, then try again.")
                status = 429
            elif user := authenticate(request, email=email, password=form.cleaned_data["password"]):
                limits.forget("account", email)
                if user.two_step:
                    # Not signed in yet: only this note says that the password was right.
                    known = user.get_session_auth_hash()
                    halfway = {"user": user.pk, "known": known, "at": time.time(), "next": after}
                    request.session["halfway"] = halfway
                    return redirect("accounts:code")
                login(request, user)
                return redirect(after)
            else:
                form.add_error(None, "That email and password do not match.")
    context = {"form": form, "next": after}
    return render(request, "accounts/sign_in.html", context, status=status)


@access(PUBLIC)
@never_cache
def code(request):
    """The second step. Ten minutes and ten tries, then back to the password."""
    halfway = request.session.get("halfway") or {}
    user = User.objects.filter(pk=halfway.get("user"), is_active=True).first()
    fresh = time.time() - halfway.get("at", 0) < 600
    if not user or not fresh or user.get_session_auth_hash() != halfway["known"]:
        request.session.pop("halfway", None)
        return redirect("accounts:sign-in")
    form = forms.CodeForm(request.POST or None)
    if form.is_bound and form.is_valid():
        if not limits.allow("code", user.pk, 10, 15):
            form.add_error(None, "Too many tries. Wait 15 minutes, then try again.")
        elif two_step.check(user, form.cleaned_data["code"]):
            limits.forget("code", user.pk)
            del request.session["halfway"]
            login(request, user, "django.contrib.auth.backends.ModelBackend")
            return redirect(halfway["next"])
        else:
            form.add_error("code", "That code is not right, or was used already.")
    context = {
        "form": form,
        "title": "Enter your code",
        "intro": "Open the app on your phone that shows your codes. "
        "If you have lost it, use one of your recovery codes.",
        "button": "Sign in",
        "back": reverse("accounts:sign-in"),
    }
    return render(request, "form.html", context, status=422 if form.is_bound else 200)


@access(MEMBER)
@before_two_step
@never_cache
def two_step_page(request):
    """Turns it on, or shows that it is on."""
    if request.user.two_step:
        left = len(request.user.recovery)
        return render(request, "accounts/two_step_on.html", {"left": left})
    # Kept the same until it works, so reloading the page does not spoil the phone's copy.
    secret = request.session.setdefault("new_secret", two_step.new_secret())
    form = forms.CodeForm(request.POST or None)
    if form.is_bound and form.is_valid():
        code = "".join(form.cleaned_data["code"].split())
        if not limits.allow("code", request.user.pk, 10, 15):
            form.add_error(None, "Too many tries. Wait 15 minutes, then try again.")
        elif step := two_step.matching_step(secret, code):
            codes = two_step.turn_on(request.user, secret, step)
            del request.session["new_secret"]
            record(request.user, "Turned on two-step sign-in")
            return render(request, "accounts/recovery.html", {"codes": codes})
        else:
            form.add_error("code", "That is not the code. Try the one showing now.")
    context = {
        "form": form,
        "picture": two_step.picture(request.user, secret),
        "secret": " ".join(secret[i : i + 4] for i in range(0, len(secret), 4)),
        "must": needs_two_step(request.user),
    }
    return render(request, "accounts/two_step.html", context, status=422 if form.is_bound else 200)


@access(MEMBER)
@never_cache
def two_step_off(request):
    def done(form):
        two_step.turn_off(request.user)
        record(request.user, "Turned off two-step sign-in")

    return form_page(
        request,
        forms.PasswordForm(request.user, request.POST or None),
        title="Turn off two-step sign-in",
        intro="To move to a new phone, turn it off here and set it up again.",
        button="Turn it off",
        done=done,
        then="accounts:two-step",
        back="accounts:two-step",
    )


@access(PUBLIC)
@before_two_step
@require_POST
def sign_out(request):
    logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


def _join(request, form, *, invite, title, button, intro=""):
    """Makes the account and signs in."""
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                # Taken before anything else, so one link makes one account.
                fresh = Invite.objects.filter(pk=invite.pk, used_at=None)
                if not fresh.update(used_at=timezone.now()):
                    raise Http404
                user = form.save()
                record(user, "Joined", user)
        except IntegrityError:
            form.add_error(None, "Somebody just took that email. Ask an admin for help.")
        else:
            login(request, user)
            return redirect(_after(request))
    context = {"form": form, "title": title, "button": button, "intro": intro}
    context["next"] = _after(request)
    return render(request, "form.html", context, status=422 if form.is_bound else 200)


@access(PUBLIC)
@never_cache
def join(request, token):
    invite = Invite.objects.find(token)
    if invite is None:
        return render(request, "accounts/dead_link.html", status=404)
    form = forms.JoinForm(request.POST or None, email=invite.email, role=invite.role)
    return _join(
        request,
        form,
        invite=invite,
        title=f"Join {project.NAME}",
        button="Join",
        intro=f"You will sign in with {invite.email}.",
    )


@access(MEMBER)
@never_cache
def me(request):
    form = forms.ProfileForm(request.POST or None, instance=request.user)
    if form.is_bound and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect("accounts:me")
    status = 422 if form.is_bound else 200
    return render(request, "accounts/me.html", {"form": form}, status=status)


@access(MEMBER)
@never_cache
def change_password(request):
    def done(form):
        # Signs out every other device, and keeps this one.
        update_session_auth_hash(request, form.save())
        record(request.user, "Changed password")
        messages.success(request, "Your password is changed. Other devices are signed out.")

    return form_page(
        request,
        forms.ChangePasswordForm(request.user, request.POST or None),
        title="Change password",
        button="Change password",
        done=done,
        then="accounts:me",
        back="accounts:me",
    )


def _reset_address(request, user):
    path = reverse("accounts:reset", args=[encode(str(user.pk).encode()), tokens.make_token(user)])
    return request.build_absolute_uri(path)


@access(PUBLIC)
@never_cache
def forgot(request):
    return render(request, "accounts/forgot_by_hand.html")


@access(PUBLIC)
@never_cache
def reset(request, uid, token):
    try:
        user = User.objects.get(pk=int(urlsafe_base64_decode(uid)), is_active=True)
    except (ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is None or not tokens.check_token(user, token):
        return render(request, "accounts/dead_link.html", status=404)

    def done(form):
        form.save()
        record(user, "Reset password")
        messages.success(request, "Your password is changed. Sign in with the new one.")

    return form_page(
        request,
        forms.NewPasswordForm(user, request.POST or None),
        title="Choose a new password",
        done=done,
        then="accounts:sign-in",
    )


@access(ADMIN)
@never_cache
def people_page(request):
    form = forms.InviteForm(request.POST or None)
    link = None
    if form.is_bound and form.is_valid():
        email, role = form.cleaned_data["email"], form.cleaned_data["role"]
        link = request.build_absolute_uri(
            Invite.objects.make(email=email, role=role, by=request.user)
        )
        record(request.user, f"Invited as {project.ROLES[role]}", email)
        form = forms.InviteForm()
    search = request.GET.get("q", "").strip()
    rows = User.objects.all()
    if search:
        rows = rows.filter(name__icontains=search) | rows.filter(email__icontains=search)
    context = {
        "form": form,
        "link": link,
        "search": search,
        "page": page_of(request, rows),
        "invites": Invite.objects.filter(used_at=None)[:50],
    }
    return render(request, "accounts/people.html", context, status=422 if form.is_bound else 200)


@access(ADMIN)
@never_cache
def person(request, pk):
    user = get_object_or_404(User, pk=pk)
    link = None
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "role" and request.POST.get("role") in project.ROLES:
                people.set_role(user, request.POST["role"], request.user)
                messages.success(request, f"{user.name} is now: {user.role_name}.")
            elif action in ("stop", "allow"):
                people.set_active(user, action == "allow", request.user)
                verb = "can sign in again" if action == "allow" else "is signed out everywhere"
                messages.success(request, f"{user.name} {verb}.")
            elif action == "reset" and user.is_active:
                link = _reset_address(request, user)
                record(request.user, "Made a password link", user)
            elif action == "two-step-off":
                two_step.turn_off(user)
                record(request.user, "Turned off two-step sign-in for", user)
                messages.success(request, f"{user.name} signs in with only a password now.")
        except people.LastAdmin:
            messages.error(request, "There must be at least one admin who can sign in.")
        if link is None:
            return redirect("accounts:person", pk=pk)
    form = forms.RoleForm(initial={"role": user.role})
    return render(request, "accounts/person.html", {"person": user, "form": form, "link": link})


@access(ADMIN)
@require_POST
def withdraw(request, pk):
    invite = get_object_or_404(Invite, pk=pk, used_at=None)
    record(request.user, "Withdrew invitation", invite.email)
    invite.delete()
    return redirect("accounts:people")
