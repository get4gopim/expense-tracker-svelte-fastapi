import pytest

from app.database_url import asyncpg_database_url


def test_maps_aiven_psycopg_sslmode_to_asyncpg_ssl_without_exposing_credentials():
    url = asyncpg_database_url(
        "postgresql://avnadmin:encoded%40password@db.example:25072/expense_tracker?sslmode=require"
    )

    assert url.drivername == "postgresql+asyncpg"
    assert url.query["ssl"] == "require"
    assert "sslmode" not in url.query
    assert "encoded" not in str(url)


def test_supports_legacy_postgres_scheme():
    url = asyncpg_database_url("postgres://user:pass@localhost:5432/expense")

    assert url.drivername == "postgresql+asyncpg"


def test_rejects_conflicting_ssl_parameters():
    with pytest.raises(ValueError, match="only one"):
        asyncpg_database_url("postgresql://user:pass@localhost/expense?sslmode=require&ssl=verify-full")
