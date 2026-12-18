"""API-level regressions for tenant isolation, auth and webhook hardening.

Runs the real FastAPI app against an in-memory Mongo (mongomock), so no
database or network is needed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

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
        import main  # noqa: PLC0415

        yield main
    finally:
        pymongo.MongoClient = real_client


@pytest.fixture(scope="module")
def client(app_main):
    from fastapi.testclient import TestClient

    return TestClient(app_main.app)


def _login(client, email, password, ip):
    r = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": ip},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _register(client, email, password="other-password-123"):
    r = client.post(
        "/auth/register",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": f"10.1.0.{abs(hash(email)) % 200}"},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_advisor_does_not_leak_other_users_profile(app_main, client):
    owner = app_main.users_col.find_one({"email": OWNER_EMAIL})
    app_main.user_learned_facts.insert_one(
        {
            "user_id": owner["_id"],
            "fact_type": "advisor_profile",
            "key": "preferred_name",
            "key_norm": "preferred_name",
            "value": "Zephyrine",
        }
    )
    other = _register(client, "leak-check@example.com")
    r = client.post(
        "/advisor/decision-comment",
        json={"action": "category_change"},
        headers=_auth(other),
    )
    assert r.status_code == 200, r.text
    assert "Zephyrine" not in r.text


def test_goal_reorder_is_scoped_and_returns_summary(app_main, client):
    owner_token = _login(client, OWNER_EMAIL, OWNER_PASSWORD, "10.2.0.1")
    r = client.post(
        "/planning/goals",
        json={"name": "Owner goal", "manual_price": 10000, "lookup_price": False},
        headers=_auth(owner_token),
    )
    assert r.status_code == 200, r.text
    owner_goal = app_main.planning_goals.find_one({"name": "Owner goal"})
    before = owner_goal["priority"]

    other = _register(client, "reorder@example.com")
    r = client.put(
        "/planning/goals/reorder",
        json={"ordered_ids": [str(owner_goal["_id"]), str(owner_goal["_id"])]},
        headers=_auth(other),
    )
    assert r.status_code == 200, r.text  # used to 500 (missing request arg)
    assert app_main.planning_goals.find_one({"_id": owner_goal["_id"]})["priority"] == before


def test_goal_contribute_returns_ok_once(app_main, client):
    token = _register(client, "contribute@example.com")
    r = client.post(
        "/planning/goals",
        json={"name": "Bike", "manual_price": 50000, "lookup_price": False},
        headers=_auth(token),
    )
    assert r.status_code == 200, r.text
    goal = app_main.planning_goals.find_one({"name": "Bike"})
    r = client.post(
        f"/planning/goals/{goal['_id']}/contribute",
        json={"amount": 1000},
        headers=_auth(token),
    )
    assert r.status_code == 200, r.text  # used to 500 after saving, so retries double-counted


def test_report_settings_do_not_inherit_legacy_global_recipient(app_main, client):
    app_main.app_settings.update_one(
        {"_id": "monthly_report"},
        {"$set": {"recipient_email": "legacy-owner@example.com", "email_enabled": True}},
        upsert=True,
    )
    token = _register(client, "reports@example.com")
    r = client.get("/reports/monthly-settings", headers=_auth(token))
    assert r.status_code == 200, r.text
    assert r.json()["recipient_email"] == ""


def test_password_change_revokes_old_sessions(client):
    old = _register(client, "rotate@example.com", password="first-password-1")
    time.sleep(1.1)  # tokens carry whole-second iat
    r = client.post(
        "/auth/change-password",
        json={"current_password": "first-password-1", "new_password": "second-password-2"},
        headers=_auth(old),
    )
    assert r.status_code == 200, r.text
    new = r.json()["access_token"]
    assert client.get("/auth/me", headers=_auth(old)).status_code == 401
    assert client.get("/auth/me", headers=_auth(new)).status_code == 200


def test_login_rate_limit_ignores_spoofed_forwarded_for(client):
    import rate_limit

    rate_limit._hits.clear()
    codes = []
    for i in range(25):
        r = client.post(
            "/auth/login",
            json={"email": f"nobody{i}@example.com", "password": "wrong-password"},
            # Client-chosen first hop changes; proxy-appended last hop doesn't.
            headers={"X-Forwarded-For": f"203.0.113.{i}, 198.51.100.7"},
        )
        codes.append(r.status_code)
    assert 429 in codes
    rate_limit._hits.clear()


def test_webhook_body_too_large_is_rejected(client):
    r = client.post(
        "/sms-webhook/sometoken123",
        content=b"x" * (300 * 1024),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_new_jobs_routes_are_not_public_by_default(app_main):
    assert app_main._is_public_path("/jobs/monthly-report")
    assert not app_main._is_public_path("/jobs/anything-else")


def test_resend_signature_verification():
    from resend_inbound import verify_webhook_signature

    key = b"0123456789abcdef0123456789abcdef"
    secret = "whsec_" + base64.b64encode(key).decode()
    body = b'{"type":"email.received"}'
    ts = str(int(time.time()))
    sig = base64.b64encode(
        hmac.new(key, f"msg_1.{ts}.".encode() + body, hashlib.sha256).digest()
    ).decode()
    good = {"svix-id": "msg_1", "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}
    assert verify_webhook_signature(body, good, secret=secret)
    assert not verify_webhook_signature(body + b" ", good, secret=secret)
    stale = {**good, "svix-timestamp": str(int(ts) - 3600)}
    assert not verify_webhook_signature(body, stale, secret=secret)
    assert not verify_webhook_signature(body, good, secret="")


def test_resend_email_id_must_be_an_id():
    import resend_inbound

    resend_inbound.RESEND_API_KEY = resend_inbound.RESEND_API_KEY or "test"
    with pytest.raises(RuntimeError, match="invalid email_id"):
        resend_inbound.fetch_received_email("../../domains")


def test_jwt_secret_never_falls_back_to_api_key():
    env = {k: v for k, v in os.environ.items() if k not in {"JWT_SECRET", "ENV", "APP_ENV"}}
    env.update(ENV="production", API_KEY="x" * 40)
    r = subprocess.run(
        [sys.executable, "-c", "import auth_users"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0
    assert "JWT_SECRET" in r.stderr


def test_learned_facts_refuse_unscoped_queries():
    from learned_facts import advisor_profile_from_facts, facts_for_ai_context

    with pytest.raises(ValueError, match="user_id"):
        advisor_profile_from_facts(mongomock.MongoClient().db.facts)
    with pytest.raises(ValueError, match="user_id"):
        facts_for_ai_context(mongomock.MongoClient().db.facts)
