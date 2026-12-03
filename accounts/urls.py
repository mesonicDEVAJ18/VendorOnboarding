from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("sample-data.zip", views.sample_data, name="sample_data"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("password/forgot/", views.password_forgot, name="password_forgot"),
    path("password/set/<uidb64>/<token>/", views.PasswordSetView.as_view(), name="password_set"),
]
