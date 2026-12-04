from django.contrib import admin
from django.urls import include, path

from accounts.views import admin_login

from . import views

urlpatterns = [
    # Team login lives at /login/ (accounts); the admin's own login page redirects there.
    path("admin/login/", admin_login),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("onboarding.urls")),
    path("", include("onboarding.team_urls")),
    path("healthz/", views.healthz, name="healthz"),
    path("health/", views.health, name="health"),
    path("jobs/daily/", views.daily_job, name="daily_job"),
    path("ui/", views.styleguide, name="styleguide"),
    path("ui/email/", views.styleguide_email, name="styleguide_email"),
]
