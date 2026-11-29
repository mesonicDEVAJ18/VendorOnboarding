from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Team member login. Vendors never get a User; they use signed links."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        REVIEWER = "reviewer", "Reviewer"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.REVIEWER)

    @property
    def is_admin_role(self) -> bool:
        """Admins can invite vendors and manage the team; superusers always can."""
        return self.is_superuser or self.role == self.Role.ADMIN
