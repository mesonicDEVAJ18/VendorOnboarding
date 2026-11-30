"""Team forms. Always English (the team UI is never translated)."""

from django import forms
from django.conf import settings

from .models import Vendor


class InviteForm(forms.Form):
    """Issue 2.2: who to invite. The reference is assigned on save."""

    name = forms.CharField(
        label="Vendor name", max_length=Vendor._meta.get_field("name").max_length,
        widget=forms.TextInput(attrs={"autocomplete": "organization", "autofocus": True}),
    )
    email = forms.EmailField(
        label="Email", help_text="The only address that can receive this vendor's links. It can't be changed later.",
        widget=forms.EmailInput(attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}),
    )
    language = forms.ChoiceField(
        label="Language", choices=settings.LANGUAGES, initial=settings.LANGUAGE_CODE,
        help_text="For the vendor's emails, form and status page.",
    )

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if not name:
            raise forms.ValidationError("Enter the vendor's name.")
        return name
