from django.contrib import admin
from django.urls import include, path

from accounts.views import admin_login

from . import views

admin.site.site_header = "Vendor Onboarding"
admin.site.site_title = "Vendor Onboarding"
admin.site.index_title = "Onboarding tracker"
admin.site.site_url = None  # no public site at "/"; hides the admin's "View site" link

urlpatterns = [
    # Team login lives at /login/ (accounts); the admin's own login page redirects there.
    path("admin/login/", admin_login),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("onboarding.urls")),
    path("", include("onboarding.team_urls")),
    path("healthz/", views.healthz, name="healthz"),
    path("jobs/daily/", views.daily_job, name="daily_job"),
    path("ui/", views.styleguide, name="styleguide"),
    path("ui/email/", views.styleguide_email, name="styleguide_email"),
]
