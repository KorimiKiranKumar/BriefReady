import os
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import close_mongo_connection, connect_to_mongo, mongo, validate_mongo_uri
from app.main import app


def test_production_settings_enforce_no_localhost_fallback_and_strict_cors():
    prod = Settings(
        environment="production",
        cors_origins="https://briefready.netlify.app/, *, https://custom.briefready.io ",
    )
    assert prod.is_production is True
    assert prod.mongodb_uri == ""
    assert prod.cors_origin_list == [
        "https://briefready.netlify.app",
        "https://custom.briefready.io",
    ]


def test_validate_mongo_uri_rejects_invalid_and_accepts_atlas_srv(monkeypatch):
    from app import database as db_mod

    monkeypatch.setattr(db_mod.settings, "environment", "production")
    assert validate_mongo_uri("") is not None
    assert validate_mongo_uri("mongodb+srv://user:<db_password>@cluster0.mongodb.net/") is not None
    assert validate_mongo_uri("mongodb://127.0.0.1:27017") is not None
    assert validate_mongo_uri("mongodb://localhost:27017") is not None
    assert validate_mongo_uri("http://cluster0.mongodb.net") is not None
    assert validate_mongo_uri("mongodb+srv://user:secret@cluster0.mongodb.net/?retryWrites=true&w=majority") is None


@pytest.mark.asyncio
async def test_health_reports_disconnected_when_mongo_unconfigured(monkeypatch):
    from app import database as db_mod

    monkeypatch.setattr(db_mod.settings, "environment", "production")
    monkeypatch.setattr(db_mod.settings, "mongodb_uri", "")
    await connect_to_mongo()
    assert mongo.client is None
    assert mongo.db is None

    with TestClient(app) as client:
        # Override lifespan's connect_to_mongo result by ensuring unconfigured URI stays disconnected
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "degraded"
        assert body["database"] == "disconnected"
        assert body["environment"] == "production"

        root_resp = client.get("/")
        assert root_resp.status_code == 200
        assert root_resp.json()["environment"] == "production"

    await close_mongo_connection()


def test_production_cors_allows_configured_origin_and_blocks_localhost():
    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env["CORS_ORIGINS"] = "https://briefready.netlify.app/"
    env["MONGODB_URI"] = ""

    code = (
        "from fastapi.testclient import TestClient; "
        "from app.main import app; "
        "c = TestClient(app); "
        "r1 = c.options('/api/health', headers={'Origin': 'https://briefready.netlify.app', 'Access-Control-Request-Method': 'GET'}); "
        "r2 = c.options('/api/health', headers={'Origin': 'http://localhost:5173', 'Access-Control-Request-Method': 'GET'}); "
        "assert r1.status_code == 200 and r1.headers.get('access-control-allow-origin') == 'https://briefready.netlify.app'; "
        "assert r2.status_code == 400 and r2.headers.get('access-control-allow-origin') is None"
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
