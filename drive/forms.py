from django import forms

from drive import names


class NameForm(forms.Form):
    name = forms.CharField(
        max_length=names.MOST, strip=False, widget=forms.TextInput(attrs={"autocomplete": "off"})
    )


class ShareForm(NameForm):
    folder = forms.ChoiceField(label="Folder in Family Drive", required=False)
    field_order = ["folder", "name"]

    def __init__(self, *args, folders, **options):
        super().__init__(*args, **options)
        self.fields["folder"].choices = [("", "Family Drive"), *folders]
