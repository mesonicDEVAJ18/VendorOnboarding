from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Team member login (admin or reviewer).

    Defined before the first migration so the user model can grow without a
    painful swap later. The role field arrives with the data model (issue 0.2).
    """
