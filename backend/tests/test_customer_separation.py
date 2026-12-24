"""One customer's history must never shape, or survive in, another customer's account."""

from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from auth_users import USER_OWNED_COLLECTIONS
from tests.conftest import auth, register


def _user_id(app_main, email):
    return app_main.users_col.find_one({"email": email})["_id"]


def test_learned_categories_stay_with_their_owner(app_main, client):
    register(client, "learner@example.com")
    register(client, "neighbour@example.com")
    learner, neighbour = (_user_id(app_main, f"{n}@example.com") for n in ("learner", "neighbour"))
    store = app_main.get_vector_store(app_main.db)
    store.upsert_merchant_knowledge(
        description="QWERTYMART kochi", category="Groceries", merchant_key="qwertymart", user_id=learner
    )
    assert store.match_merchant_knowledge("QWERTYMART kochi", user_id=learner)
    assert store.match_merchant_knowledge("QWERTYMART kochi", user_id=neighbour) == []
    assert store.match_merchant_knowledge("QWERTYMART kochi") == []

    app_main.transactions.insert_one(
        {"user_id": learner, "merchant": "QWERTYMART", "raw_text": "QWERTYMART", "category": "Groceries",
         "type": "debit", "amount": 5.0, "received_at": datetime.now(timezone.utc)}
    )
    assert app_main._get_import_rag(learner).suggest_category("QWERTYMART")
    assert app_main._get_import_rag(neighbour).suggest_category("QWERTYMART") is None


def test_deleting_an_account_removes_everything_it_owned(app_main, client):
    token = register(client, "leaver@example.com")
    uid = _user_id(app_main, "leaver@example.com")
    link = client.get("/linked-accounts?reveal=true", headers=auth(token)).json()["items"][0]
    client.post(f"/sms-webhook/{link['webhook_token']}", json={"sender": "x", "body": "hello"})
    csv = "Date,Narration,Debit,Credit,Balance\n2026-12-01,SWIGGY ORDER,20.00,,1000\n"
    client.post(
        "/statements/upload",
        files={"file": ("a.csv", csv, "text/csv")},
        data={"bank": "ICICI Bank"},
        headers=auth(token),
    )
    r = client.request("DELETE", "/auth/me", json={"password": "other-password-123"}, headers=auth(token))
    assert r.status_code == 200, r.text
    left = {
        name: app_main.db[name].count_documents({"user_id": uid})
        for name in (*USER_OWNED_COLLECTIONS, "app_settings")
    }
    assert not any(left.values()), left
    assert app_main.db["import_rag_examples"].count_documents({"user_id": {"$exists": False}}) == 0


def test_scrub_counts_first_and_only_changes_on_apply(app_main):
    from scripts.scrub_old_messages import scrub

    db = app_main.db
    owner = ObjectId()
    db["webhook_events"].insert_one({"user_id": owner, "reason": "x", "body": "482913 is your OTP"})
    db["merchant_knowledge"].insert_one({"description": "old shared row"})
    assert scrub(db, apply=False)["delivery logs with text"] >= 1
    assert db["webhook_events"].find_one({"user_id": owner})["body"]
    scrub(db, apply=True)
    row = db["webhook_events"].find_one({"user_id": owner})
    assert "body" not in row and row["reason"] == "x"
    assert db["merchant_knowledge"].count_documents({"user_id": {"$exists": False}}) == 0


def test_account_with_a_live_subscription_is_not_deleted_until_billing_stops(
    app_main, client, monkeypatch
):
    token = register(client, "payer@example.com")
    uid = _user_id(app_main, "payer@example.com")
    app_main.users_col.update_one(
        {"_id": uid}, {"$set": {"stripe_subscription_id": "sub_1", "subscription_status": "active"}}
    )
    cancelled = []
    delete = lambda: client.request(  # noqa: E731
        "DELETE", "/auth/me", json={"password": "other-password-123"}, headers=auth(token)
    )

    def stripe_down(_user):
        raise RuntimeError("stripe down")

    monkeypatch.setattr(app_main, "cancel_subscription", stripe_down)
    assert delete().status_code == 502
    assert app_main.users_col.find_one({"_id": uid})

    monkeypatch.setattr(app_main, "cancel_subscription", lambda u: cancelled.append(u["stripe_subscription_id"]))
    assert delete().status_code == 200
    assert cancelled == ["sub_1"]
    assert app_main.users_col.find_one({"_id": uid}) is None


def test_csv_export_has_named_columns_and_india_dates(app_main, client):
    token = register(client, "export@example.com")
    app_main.transactions.insert_one(
        {"user_id": _user_id(app_main, "export@example.com"), "merchant": "KSEB", "type": "debit",
         "amount": 5.0, "category": "Bills & Utilities", "bank": "ICICI Bank",
         "received_at": datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc)}
    )
    lines = client.get("/export?format=csv", headers=auth(token)).text.splitlines()
    assert lines[0] == "section,date,type,amount,merchant,category,bank"
    assert lines[1].startswith("transaction,2026-12-01,debit,5.0,")
