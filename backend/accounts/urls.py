from django.urls import path

from .api import AccountView, LoginView, LogoutView, RefreshView, RegisterView

urlpatterns = [
    path("auth/register", RegisterView.as_view()),
    path("auth/login", LoginView.as_view()),
    path("auth/refresh", RefreshView.as_view()),
    path("auth/logout", LogoutView.as_view()),
    path("me", AccountView.as_view()),
]
