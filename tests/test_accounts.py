from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from accounts.models import Account
from django.core.cache import cache
from django.db import close_old_connections
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken


@pytest.mark.django_db
def test_register_login_rotate_and_revoke_refresh():
    client = APIClient()
    credentials = {
        "email": " Student@EXAMPLE.test ",
        "password": "random-long-password-057!",
    }
    registration = client.post("/api/v1/auth/register", credentials, format="json")
    assert registration.status_code == 201
    assert registration.json()["email"] == "student@example.test"
    assert "password" not in registration.json()
    assert (
        client.post("/api/v1/auth/register", credentials, format="json").status_code
        == 400
    )
    credentials["email"] = credentials["email"].strip()
    tokens = client.post("/api/v1/auth/login", credentials, format="json").json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.get("/api/v1/me").json()["email"] == "student@example.test"
    rotated = client.post(
        "/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json"
    )
    assert rotated.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json"
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/logout", {"refresh": rotated.json()["refresh"]}, format="json"
        ).status_code
        == 204
    )
    assert (
        client.post(
            "/api/v1/auth/refresh",
            {"refresh": rotated.json()["refresh"]},
            format="json",
        ).status_code
        == 401
    )


def test_expired_access_and_preferences(api, account):
    updated = api.patch(
        "/api/v1/me",
        {"timezone": "Europe/Berlin", "reminder_minutes": 20},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.json()["timezone"] == "Europe/Berlin"
    assert (
        api.patch(
            "/api/v1/me", {"timezone": "missing/timezone"}, format="json"
        ).status_code
        == 400
    )
    token = AccessToken.for_user(account)
    token.set_exp(lifetime=timedelta(seconds=-5))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/v1/me").status_code == 401


def test_disabled_account_and_login_throttling(account):
    token = AccessToken.for_user(account)
    account.is_active = False
    account.save(update_fields=["is_active"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/v1/me").status_code == 401
    client.credentials()
    cache.clear()
    try:
        for _ in range(30):
            assert (
                client.post(
                    "/api/v1/auth/login", {"email": account.email, "password": "wrong"}
                ).status_code
                == 401
            )
        response = client.post(
            "/api/v1/auth/login", {"email": account.email, "password": "wrong"}
        )
        assert response.status_code == 429
        assert response.json()["retryable"] is True
    finally:
        cache.clear()


@pytest.mark.django_db(transaction=True)
def test_concurrent_refresh_consumes_a_token_once():
    email = "concurrent@example.test"
    password = "random-long-password-057!"
    Account.objects.create_user(email=email, password=password)
    result = APIClient().post(
        "/api/v1/auth/login", {"email": email, "password": password}, format="json"
    )
    token = result.json()["refresh"]
    start = Barrier(2)

    def refresh():
        close_old_connections()
        try:
            start.wait(timeout=5)
            return (
                APIClient()
                .post("/api/v1/auth/refresh", {"refresh": token}, format="json")
                .status_code
            )
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: refresh(), range(2))) == [200, 401]
