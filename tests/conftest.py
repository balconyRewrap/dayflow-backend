import pytest
from accounts.models import Account
from rest_framework.test import APIClient


@pytest.fixture
def account(db):
    return Account.objects.create_user(
        email="study@example.test", password="random-long-password-057!"
    )


@pytest.fixture
def api(account):
    client = APIClient()
    client.force_authenticate(account)
    return client
