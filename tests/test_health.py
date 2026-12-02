import pytest
from django.db import OperationalError


def test_liveness_without_database(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_with_postgresql(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_masks_connection_errors(client, monkeypatch):
    def unavailable():
        raise OperationalError("private connection details")

    monkeypatch.setattr("config.urls.connection.cursor", unavailable)
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
