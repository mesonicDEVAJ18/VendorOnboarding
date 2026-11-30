import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
from django.db import connection
from django.urls import reverse


def test_custom_user_model():
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert get_user_model()._meta.label == "accounts.User"


def test_database_is_postgres():
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_django_mail_is_blocked(settings):
    # pytest-django swaps in locmem during tests; restore the real setting.
    settings.EMAIL_BACKEND = "config.email.GmailServiceOnlyBackend"
    with pytest.raises(ImproperlyConfigured):
        send_mail("subject", "body", "from@example.com", ["to@example.com"])


@pytest.mark.django_db
def test_database_connection():
    connection.ensure_connection()
    assert connection.is_usable()


@pytest.mark.django_db
def test_healthz(client):
    response = client.get(reverse("healthz"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_login_page(client):
    assert client.get("/login/").status_code == 200
    assert client.get("/admin/login/?next=/admin/")["Location"] == "/login/?next=/admin/"


@pytest.mark.django_db
def test_create_superuser():
    user = get_user_model().objects.create_superuser("admin@example.com", "pw-123456!")
    assert user.is_staff and user.is_superuser
