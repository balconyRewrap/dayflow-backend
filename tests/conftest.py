import pytest
from accounts.models import Account
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken


@pytest.fixture
def account(db):
    return Account.objects.create_user(
        email="study@example.test", password="random-long-password-057!"
    )


@pytest.fixture
def api(account):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(account)}")
    return client
