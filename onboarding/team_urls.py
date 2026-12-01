"""Team routes. Names match the team nav (onboarding/templatetags/ui.py: TEAM_NAV)."""

from django.urls import path

from . import team_views

urlpatterns = [
    path("tracker/", team_views.tracker_view, name="tracker"),
    path("tracker/<str:reference>/", team_views.vendor_detail, name="vendor_detail"),
    path("review/", team_views.review_queue, name="review_queue"),
    path("review/<str:reference>/", team_views.review_detail, name="review_detail"),
    path("review/<str:reference>/decide/", team_views.review_decide, name="review_decide"),
    path("analytics/", team_views.analytics_view, name="analytics"),
    path("audit/", team_views.audit_trail, name="audit_trail"),
    path("audit/audit-trail.log", team_views.audit_trail_log, name="audit_trail_log"),
    path("invite/", team_views.invite_vendor, name="invite_vendor"),
    path("tracker/<str:reference>/v<int:version>/", team_views.step_through, name="step_through"),
    path("inbox/check/", team_views.check_inbox, name="check_inbox"),
    path("vendors/<str:reference>/record-pack.zip", team_views.record_pack, name="record_pack"),
    path("vendors/<str:reference>/resend-invite/", team_views.resend_invite, name="resend_invite"),
]
