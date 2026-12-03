from django.contrib.admin.apps import AdminConfig as DjangoAdminConfig


class AdminConfig(DjangoAdminConfig):
    """django.contrib.admin with the admins-only site (#98)."""

    default_site = "config.admin.TeamAdminSite"
