from django import forms
from django.contrib.auth import password_validation

from accounts.models import User
from config import project
from core.access import MEMBER


class SignInForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}), strip=False
    )


class PasswordField(forms.CharField):
    def __init__(self, **options):
        super().__init__(
            strip=False,
            widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
            help_text="At least 12 characters. A few words in a row work well.",
            **options,
        )


class CodeForm(forms.Form):
    code = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "autocapitalize": "none"}),
    )


class NewPasswordForm(forms.Form):
    password = PasswordField(label="New password")

    def __init__(self, user, *args, **options):
        self.user = user
        super().__init__(*args, **options)

    def clean_password(self):
        password = self.cleaned_data["password"]
        password_validation.validate_password(password, self.user)
        return password

    def save(self):
        self.user.set_password(self.cleaned_data["password"])
        self.user.save(update_fields=["password"])
        return self.user


class ChangePasswordForm(NewPasswordForm):
    current = forms.CharField(
        label="Current password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    field_order = ["current", "password"]

    def clean_current(self):
        if not self.user.check_password(self.cleaned_data["current"]):
            raise forms.ValidationError("That is not your current password.")
        return self.cleaned_data["current"]


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["name"]
        help_texts = {"name": "The family sees this beside the files you share."}


class JoinForm(forms.ModelForm):
    """Used with an invitation, which fixes the email and the role."""

    password = PasswordField()

    class Meta:
        model = User
        fields = ["name"]
        labels = {"name": "Your name"}
        help_texts = {"name": "The family sees this beside the files you share."}
        widgets = {"name": forms.TextInput(attrs={"autocomplete": "name"})}

    def __init__(self, *args, email, role, **options):
        super().__init__(*args, **options)
        self.role = role
        self.email = email

    def clean(self):
        data = super().clean()
        password = data.get("password")
        if password:
            someone = User(email=self.email, name=data.get("name", ""))
            try:
                password_validation.validate_password(password, someone)
            except forms.ValidationError as error:
                self.add_error("password", error)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.email
        user.role = self.role
        user.set_password(self.cleaned_data["password"])
        user.save()
        return user


class InviteForm(forms.Form):
    email = forms.EmailField(
        help_text="What they sign in with. Heaven sends no email: you pass the link on yourself."
    )
    role = forms.ChoiceField()

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.fields["role"].choices = list(project.ROLES.items())
        self.fields["role"].initial = MEMBER

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Somebody with this email has an account already.")
        return email


class RoleForm(forms.Form):
    role = forms.ChoiceField()

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.fields["role"].choices = list(project.ROLES.items())


class PasswordForm(forms.Form):
    password = forms.CharField(
        label="Your password, to be sure it is you",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, user, *args, **options):
        self.user = user
        super().__init__(*args, **options)

    def clean_password(self):
        if not self.user.check_password(self.cleaned_data["password"]):
            raise forms.ValidationError("That is not your password.")
        return self.cleaned_data["password"]
