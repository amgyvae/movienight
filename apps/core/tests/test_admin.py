"""The admin pages open without errors and the actions work."""

from django.contrib import admin
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.status import HTTP_200_OK

from apps.users.models import User

LOGIN = "admin@test.com"


class AdminTests(TestCase):
    """Open every changelist, the dashboard and run the user actions."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Fill the database with the demo data and create an admin."""
        call_command("seed_demo", verbosity=0)
        cls.admin_user = User.objects.create_superuser(
            username="admin", email=LOGIN, password="Movie12345!"
        )

    def setUp(self) -> None:
        """Log the admin in."""
        self.client.force_login(self.admin_user)

    def test_dashboard_shows_statistics(self) -> None:
        """The home page has the user count and the genre chart."""
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertContains(response, "Movies per genre")
        self.assertIn("top_users", response.context)

    def test_every_changelist_opens(self) -> None:
        """No model page of the admin answers with an error."""
        for model in admin.site._registry:
            meta = model._meta
            url = reverse(f"admin:{meta.app_label}_{meta.model_name}_changelist")
            response = self.client.get(url)
            self.assertEqual(response.status_code, HTTP_200_OK, url)

    def test_user_actions(self) -> None:
        """Deactivate skips the current admin and activate restores users."""
        url = reverse("admin:users_user_changelist")
        ids = list(User.objects.values_list("pk", flat=True))
        self.client.post(url, {"action": "deactivate_users", "_selected_action": ids})
        self.assertTrue(User.objects.get(pk=self.admin_user.pk).is_active)
        self.assertFalse(
            User.objects.exclude(pk=self.admin_user.pk).filter(is_active=True).exists()
        )
        self.client.post(url, {"action": "activate_users", "_selected_action": ids})
        self.assertFalse(User.objects.filter(is_active=False).exists())
