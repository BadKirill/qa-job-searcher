import pytest
from pg_fixtures import personal_store, postgres_database


@pytest.fixture(autouse=True)
def isolated_search_sources(monkeypatch):
    monkeypatch.setenv("PUBLIC_SEARCH_SOURCES", "0")


@pytest.fixture
def pg_database():
    with postgres_database() as database:
        yield database


@pytest.fixture
def pg_store(pg_database):
    return personal_store(pg_database)
