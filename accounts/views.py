"""Team login and logout (issue 1.1), the home page (#98); set and reset passwords (1.2)."""

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import NoReverseMatch, reverse, reverse_lazy
from django.views.decorators.http import require_http_methods

from onboarding.audit import record

from . import passwords
from .access import is_team_member

User = get_user_model()

# Where a member lands after logging in.
HOME_URL_NAMES = ("tracker",)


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
    """`/` (#98): one calm page for anyone. Signed out: Log in. Signed in: the member's pages
    with live counts. Vendors never need it: they use the link in their email."""
    from . import demo

    context = {"demo_logins": demo.logins()}
    if is_team_member(request.user):
        from onboarding import tracker
        from onboarding.models import Vendor

        counts = dict(Vendor.objects.values_list("status").annotate(n=models.Count("pk")).order_by())
        context |= {
            "kpis": tracker.kpis(),
            "statuses": [(value, counts[value]) for value in Vendor.Status.values if counts.get(value)],
        }
    return render(request, "home.html", context)


@require_http_methods(["GET"])
def sample_data(request):
    """The home page's "Download sample data": a zip of fictional vendor PDFs and the values to type,
    new IDs on every download (onboarding.sample_pack). Open to anyone; nothing is stored."""
    from onboarding import sample_pack

    name, data = sample_pack.build()
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"
    return response


def admin_login(request):
    """The admin's own login page is replaced by the themed /login/ (keeps ?next=).
    A signed-in member who isn't an admin gets 403: the admin is for admins only (#98)."""
    if is_team_member(request.user):
        raise PermissionDenied
    url = reverse("login")
    query = request.META.get("QUERY_STRING")
    return redirect(f"{url}?{query}" if query else url)


# --- Passwords (issue 1.2) --------------------------------------------------------------


class PasswordSetView(auth_views.PasswordResetConfirmView):
    """The link from a set-password email (invite or reset). Works once."""

    template_name = "team/password_set.html"
    success_url = reverse_lazy("login")
    post_reset_login = False

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        return user if user is not None and user.is_active else None

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "days": passwords.link_lifetime_days()}

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            record("team.password_set", actor=form.user, target=form.user)
        messages.success(self.request, "Password set. Log in with your email.")
        return response


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autocapitalize": "none", "autofocus": True}),
    )


@require_http_methods(["GET", "POST"])
def password_forgot(request):
    """Ask for a set-password link. The answer is the same whether or not the address
    belongs to a member, so the page never reveals who is on the team."""
    if request.method == "POST":
        form = ForgotPasswordForm(request.POST)
        if form.is_valid():
            email = User.objects.normalize_email(form.cleaned_data["email"])
            user = User.objects.filter(email=email, is_active=True).first()
            send = user is not None and not passwords.recently_sent(email)
            with transaction.atomic():
                record("team.password_reset_requested", after={"email": email, "sent": send})
            if send:
                passwords.send_password_link(user, reason=passwords.RESET, actor="system")
            return redirect(f"{reverse('password_forgot')}?sent=1")
    else:
        form = ForgotPasswordForm()
    return render(request, "team/password_forgot.html", {
        "form": form,
        "sent": request.GET.get("sent") == "1",
        "days": passwords.link_lifetime_days(),
    })
