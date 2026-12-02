"""Team member forms (issues 1.2, 7.5), shared by the team UI's Team page and the Django admin."""

from django import forms

from .models import User


class TeamMemberForm(forms.ModelForm):
    """Guards: nobody changes their own role or switches themselves off, and the
    team always keeps at least one active admin."""

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role", "is_active")

    def __init__(self, *args, request_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.request_user = request_user

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A team member already uses this email.")
        return email

    def clean(self):
        cleaned = super().clean()
        member = self.instance
        if member.pk is None:
            return cleaned
        role = cleaned.get("role", member.role)
        active = cleaned.get("is_active", member.is_active)
        if self.request_user is not None and member.pk == self.request_user.pk:
            if role != member.role:
                self.add_error("role", "You can't change your own role. Ask another admin.")
            if not active:
                self.add_error("is_active", "You can't deactivate yourself. Ask another admin.")
        was_admin = member.is_active and member.role == User.Role.ADMIN
        stays_admin = active and role == User.Role.ADMIN
        if was_admin and not stays_admin:
            others = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(pk=member.pk)
            if not others.exists():
                raise forms.ValidationError("The team needs at least one active admin.")
        return cleaned


class AddMemberForm(TeamMemberForm):
    """A new member: no password field; they set it from the emailed link."""

    class Meta(TeamMemberForm.Meta):
        fields = ("email", "first_name", "last_name", "role")
        labels = {"email": "Work email"}
        help_texts = {"email": "Their login. It can't be changed later."}


class ChangeMemberForm(TeamMemberForm):
    """An existing member: the login address is fixed, so it isn't a field."""

    class Meta(TeamMemberForm.Meta):
        fields = ("first_name", "last_name", "role", "is_active")
        labels = {"is_active": "Active"}
        help_texts = {"is_active": "Off: they can't log in. Members are never deleted."}
