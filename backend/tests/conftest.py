"""Test defaults, plus the real FastAPI app on an in-memory Mongo (no database or network)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("ENV", "test")

mongomock = pytest.importorskip("mongomock")

BACKEND = Path(__file__).resolve().parents[1]
OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "owner-password-123"


@pytest.fixture(scope="module")
def app_main():
    import pymongo

    os.environ.update(
        ENV="test",
        MONGO_URI="mongodb://mock",
        API_KEY="k" * 40,
        SEED_USER_EMAIL=OWNER_EMAIL,
        SEED_USER_PASSWORD=OWNER_PASSWORD,
    )
    for var in ("DATABASE_URL", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "STRIPE_SECRET_KEY"):
        os.environ.pop(var, None)
    real_client = pymongo.MongoClient
    pymongo.MongoClient = mongomock.MongoClient
    try:
        sys.modules.pop("main", None)
        import main

        yield main
    finally:
        pymongo.MongoClient = real_client


@pytest.fixture(scope="module")
def client(app_main):
    from fastapi.testclient import TestClient

    return TestClient(app_main.app)


def login(client, email, password, ip):
    r = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": ip},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def register(client, email, password="other-password-123"):
    r = client.post(
        "/auth/register",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": f"10.1.0.{abs(hash(email)) % 200}"},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}
