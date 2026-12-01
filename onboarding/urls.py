"""Vendor routes. Each takes the signed link token from the URL (onboarding.access)."""

from django.urls import path

from . import views

urlpatterns = [
    path("v/form/<str:token>/", views.vendor_form, name="vendor_form"),
    path("v/fix/<str:token>/", views.vendor_correction, name="vendor_correction"),
    path("v/fix/<str:token>/resubmit/", views.vendor_resubmit, name="vendor_resubmit"),
    path("v/status/<str:token>/", views.vendor_status, name="vendor_status"),
    path("v/status/<str:token>/documents/", views.vendor_document_types, name="vendor_document_types"),
    path("v/status/<str:token>/holds/<int:hold_id>/", views.vendor_sender_hold, name="vendor_sender_hold"),
    path("v/renew/<str:token>/", views.vendor_renewal, name="vendor_renewal"),
    path("v/new-link/<str:token>/", views.new_link, name="vendor_new_link"),
    path("v/language/<str:token>/", views.vendor_language, name="vendor_language"),
]
