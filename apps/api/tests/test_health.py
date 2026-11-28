from fastapi.testclient import TestClient

from lockin_api.main import app

client = TestClient(app)


def test_root() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["application"] == "LockIn"
    assert response.json()["version"] == "0.1.0"


def test_health() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert response.json()["service"] == "lockin-api"


def test_openapi_schema() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "LockIn API"


def test_unknown_route() -> None:
    response = client.get("/unknown-route")

    assert response.status_code == 404
