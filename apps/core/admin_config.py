from django.contrib.admin.apps import AdminConfig


class DashboardAdminConfig(AdminConfig):
    """Use the dashboard site as the default admin site."""

    default_site = "apps.core.admin_site.DashboardAdminSite"
