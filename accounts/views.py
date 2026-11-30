"""Team login, logout and the team home redirect (issue 1.1)."""

from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse

from .access import is_team_member

# The team's landing page: the tracker once issue 2.11 builds it, the admin until then.
HOME_URL_NAMES = ("tracker", "admin:index")


def team_home_url() -> str:
    for name in HOME_URL_NAMES:
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    raise NoReverseMatch("No team home page is registered.")


class EmailAuthenticationForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "That email and password don't match an active team member.",
        "inactive": "This account is deactivated. Ask an admin to turn it back on.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["username"]
        field.label = "Email"
        field.widget.input_type = "email"
        field.widget.attrs.update({"autocomplete": "email", "autocapitalize": "none", "spellcheck": "false"})


class LoginView(auth_views.LoginView):
    template_name = "team/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return self.next_page or team_home_url()


class LogoutView(auth_views.LogoutView):
    """POST only (Django's default); the header's "Log out" button posts here."""

    next_page = "login"


def home(request):
    """`/`: team members go to the tracker, everyone else to the login page."""
    if is_team_member(request.user):
        return redirect(team_home_url())
    return redirect("login")


def admin_login(request):
    """The admin's own login page is replaced by the themed /login/ (keeps ?next=)."""
    url = reverse("login")
    query = request.META.get("QUERY_STRING")
    return redirect(f"{url}?{query}" if query else url)
