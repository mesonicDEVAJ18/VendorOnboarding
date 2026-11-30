from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    """Team members log in with their email address (design.pdf §7 Flow 1)."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        return (email or "").strip().lower()

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("A team member needs an email address.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)  # None gives an unusable password
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        """Break-glass account, command line only (`createsuperuser`).

        A superuser bypasses the role map, so the UI can never grant it; it is
        given the admin role so its label matches what it can do.
        """
        extra_fields["is_superuser"] = True
        extra_fields["role"] = User.Role.ADMIN
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, email):
        return self.get(email__iexact=self.normalize_email(email))


class User(AbstractUser):
    """Team member login. Vendors never get a User; they use signed links.

    What a member may do comes only from ``role`` (accounts/roles.py, read by
    accounts.backends.RoleBackend). Django's groups and per-user permissions
    are ignored and hidden. ``is_active`` is the on/off switch; ``is_staff`` is
    always true so every member can open the tracker.
    """

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        REVIEWER = "reviewer", "Reviewer"

    username = None
    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.REVIEWER)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "team member"
        verbose_name_plural = "team members"
        ordering = ["email"]

    def __str__(self):
        return self.get_full_name() or self.email

    def save(self, *args, **kwargs):
        self.email = UserManager.normalize_email(self.email)
        self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self) -> bool:
        """Admins can invite vendors and manage the team; superusers always can."""
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def role_label(self) -> str:
        return self.Role.ADMIN.label if self.is_admin_role else self.get_role_display()
