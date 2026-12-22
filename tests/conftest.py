import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent))
load_dotenv(Path(__file__).parent.parent / ".env")


@pytest.fixture(scope="session")
def db_url():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    try:
        import psycopg
        with psycopg.connect(url):
            pass
    except Exception as e:
        pytest.skip(f"DB not reachable: {e}")
    return url


@pytest.fixture
def conn(db_url):
    import psycopg
    with psycopg.connect(db_url, autocommit=False) as c:
        yield c
        c.rollback()


@pytest.fixture(scope="session")
def ollama_up():
    import httpx
    try:
        httpx.get("http://localhost:11434/api/tags", timeout=5)
        return True
    except Exception:
        return False
