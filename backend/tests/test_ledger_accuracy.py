"""The ledger must keep every real payment and store each one once."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from tests.conftest import auth, register


def _link(client, token):
    r = client.get("/linked-accounts?reveal=true", headers=auth(token))
    return r.json()["items"][0]["webhook_url"].split("/sms-webhook/")[1]


def _sms(client, link, body, sender="VM-ICICIT", **extra):
    r = client.post(f"/sms-webhook/{link}", json={"sender": sender, "body": body, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _tea(ref):
    return f"ICICI Bank Acct XX123 debited for Rs 20.00 on 24-Dec-26; TEA STALL credited. UPI:{ref}. Call 18002662"


def test_two_equal_payments_to_one_shop_are_both_kept(client):
    token = register(client, "tea@example.com")
    link = _link(client, token)
    assert _sms(client, link, _tea("634500000001"))["stored"] is True
    assert _sms(client, link, _tea("634500000002"))["stored"] is True
    assert len(client.get("/transactions", headers=auth(token)).json()) == 2


def test_the_same_message_twice_is_one_payment(client):
    token = register(client, "resend@example.com")
    link = _link(client, token)
    assert _sms(client, link, _tea("634500000003"))["stored"] is True
    assert _sms(client, link, _tea("634500000003"))["stored"] is False
    card = "INR 99.00 spent using ICICI Bank Card XX4001 on 24-Dec-26 on CAFE. Avl Limit: INR 1,000.00."
    assert _sms(client, link, card)["stored"] is True
    assert _sms(client, link, card)["stored"] is False


def test_two_automations_firing_together_store_one_payment(client):
    token = register(client, "together@example.com")
    link = _link(client, token)
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: _sms(client, link, _tea("634500000099")), range(6)))
    assert sum(r["stored"] for r in results) == 1


def test_sms_and_bank_email_for_one_payment_are_one_row(client):
    token = register(client, "both@example.com")
    link = _link(client, token)
    assert _sms(client, link, _tea("634500000004"))["stored"] is True
    r = client.post(
        f"/email-webhook/{link}",
        json={
            "from": "ICICI Bank <alerts@icicibank.com>",
            "subject": "Transaction alert",
            "text": "Your account XX123 has been debited with INR 20.00 towards teastall@okaxis. UPI reference 634500000004.",
        },
    )
    assert r.json()["stored"] is False, r.text


def test_statement_keeps_repeat_purchases_and_skips_what_sms_already_stored(client):
    token = register(client, "statement@example.com")
    link = _link(client, token)
    assert _sms(client, link, _tea("634500000005"))["stored"] is True
    day = client.get("/transactions", headers=auth(token)).json()[0]["received_at"][:10]
    csv = (
        "Date,Narration,Debit,Credit,Balance\n"
        f"{day},UPI/634500000005/TEA STALL,20.00,,1000\n"
        f"{day},UPI/634500000006/TEA STALL,20.00,,980\n"
        f"{day},UPI/634500000007/TEA STALL,20.00,,960\n"
    )
    upload = lambda: client.post(  # noqa: E731
        "/statements/upload",
        files={"file": ("icici.csv", csv, "text/csv")},
        data={"bank": "ICICI Bank"},
        headers=auth(token),
    )
    first = upload()
    assert first.status_code == 200, first.text
    assert first.json()["imported"] == 2
    assert upload().json()["imported"] == 0
    assert len(client.get("/transactions", headers=auth(token)).json()) == 3


def test_a_day_starts_at_midnight_in_india(app_main, client):
    token = register(client, "midnight@example.com")
    link = _link(client, token)
    # 1 Dec 2026, 00:30 IST is still 30 Nov in UTC
    when = datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc)
    _sms(client, link, _tea("634500000008"), timestamp=int(when.timestamp() * 1000))
    get = lambda a, b: client.get(f"/transactions?date_from={a}&date_to={b}", headers=auth(token)).json()  # noqa: E731
    assert len(get("2026-12-01", "2026-12-31")) == 1
    assert get("2026-11-01", "2026-11-30") == []
