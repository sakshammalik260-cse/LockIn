from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from lockin_api.core.exceptions import DependencyUnavailable
from lockin_api.main import create_app
from tests.factories import make_settings


@pytest.mark.parametrize(
    "database_ok,cache_ok", [(True, True), (False, True), (True, False), (False, False)]
)
def test_readiness_is_sanitized_and_liveness_survives(
    database_ok: bool, cache_ok: bool
) -> None:
    engine, cache = MagicMock(), MagicMock()
    engine.connect.return_value.__enter__.return_value.execute.return_value.scalar_one.return_value = 1
    cache.ping.return_value = True
    if not database_ok:
        engine.connect.side_effect = OperationalError(
            "secret query", {}, Exception("private URL")
        )
    if not cache_ok:
        cache.ping.side_effect = DependencyUnavailable("private URL")
    with (
        patch("lockin_api.main.create_database_engine", return_value=engine),
        patch("lockin_api.main.create_cache_client", return_value=cache),
    ):
        app = create_app(make_settings())
        with TestClient(app) as client:
            response = client.get("/health/ready")
            assert response.status_code == (200 if database_ok and cache_ok else 503)
            assert response.json()["checks"] == {
                "database": "available" if database_ok else "unavailable",
                "cache": "available" if cache_ok else "unavailable",
            }
            assert response.headers["cache-control"] == "no-store"
            assert "private" not in response.text and "secret" not in response.text
            for path in ("/health", "/health/live"):
                assert client.get(path).json() == {
                    "status": "healthy",
                    "service": "lockin-api",
                }
        engine.dispose.assert_called_once()
        cache.close.assert_called_once()
        assert app.state.database_engine is None


def test_readiness_without_lifespan_is_unavailable() -> None:
    client = TestClient(create_app())
    assert client.get("/health/ready").status_code == 503
    client.close()


def test_cors_is_explicit() -> None:
    with TestClient(
        create_app(make_settings(cors_origins=["http://localhost:3000"]))
    ) as client:
        response = client.options(
            "/health/live",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert (
            response.headers["access-control-allow-origin"] == "http://localhost:3000"
        )
        denied = client.options(
            "/health/live",
            headers={
                "Origin": "http://untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert denied.status_code == 400


def test_partial_initialization_disposes_engine() -> None:
    engine = MagicMock()
    with (
        patch("lockin_api.main.create_database_engine", return_value=engine),
        patch(
            "lockin_api.main.create_cache_client",
            side_effect=RuntimeError("constructor failed"),
        ),
        pytest.raises(RuntimeError),
        TestClient(create_app(make_settings())),
    ):
        pass
    engine.dispose.assert_called_once()


def test_cache_shutdown_failure_still_disposes_engine() -> None:
    engine, cache = MagicMock(), MagicMock()
    cache.close.side_effect = DependencyUnavailable("Cache cleanup failed")
    with (
        patch("lockin_api.main.create_database_engine", return_value=engine),
        patch("lockin_api.main.create_cache_client", return_value=cache),
        pytest.raises(DependencyUnavailable),
        TestClient(create_app(make_settings())),
    ):
        pass
    engine.dispose.assert_called_once()


def test_native_launcher_honors_validated_configuration() -> None:
    from lockin_api.main import run

    with (
        patch(
            "lockin_api.main.load_settings", return_value=make_settings(api_port=8123)
        ),
        patch("uvicorn.run") as server,
    ):
        run()
    server.assert_called_once_with(
        "lockin_api.main:app", host="127.0.0.1", port=8123, log_level="info"
    )
