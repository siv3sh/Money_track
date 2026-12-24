"""What reaches the server from phones and inboxes, and what is kept of it."""

from __future__ import annotations

import json

import pytest

from email_ingest import parse_bank_email
from tests.conftest import auth, register

DEBIT = "Sent Rs.250.00\nFrom HDFC Bank A/C *4321\nTo SWIGGY\nOn 24/12/26\nRef 634512345678"


@pytest.fixture
def phone(client, request):
    token = register(client, f"{request.node.name.lower()[:50]}@example.com")

    class Phone:
        headers = auth(token)

        @staticmethod
        def account():
            return client.get("/linked-accounts?reveal=true", headers=auth(token)).json()["items"][0]

        @classmethod
        def send(cls, **kw):
            return client.post(f"/sms-webhook/{cls.account()['webhook_token']}", **kw)

    return Phone


def test_android_template_with_line_breaks_and_quotes(phone):
    # MacroDroid pastes the SMS into the JSON text without escaping it
    body = DEBIT.replace("SWIGGY", 'SWIGGY "GOLD"')
    raw = '{"sender":"VM-HDFCBK","body":"' + body + '"}'
    r = phone.send(content=raw.encode(), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["stored"] is True, r.text
    assert r.json()["transaction"]["amount"] == 250.0


@pytest.mark.parametrize("body", ["[sms_body]", "{sms_message}", "Shortcut Input"])
def test_unfilled_template_is_explained(phone, body):
    assert "placeholder" in phone.send(json={"sender": "x", "body": body}).json()["reason"]
    assert phone.account()["last_result"] == "placeholder"


def test_test_message_confirms_the_connection_without_a_bank(client, phone):
    r = phone.send(json={"sender": "me", "body": "TALLY TEST Rs 1"})
    assert r.json()["test"] is True
    assert phone.account()["last_result"] == "test"
    assert phone.account()["last_contact_at"]
    assert client.get("/transactions", headers=phone.headers).json() == []


def test_unread_bank_alert_is_reported_not_hidden(phone):
    r = phone.send(json={"sender": "HDFCBK", "body": "HDFC Bank: money was sent, value INR 0.00 for ref A"})
    assert r.json()["stored"] is False
    assert phone.account()["last_result"] == "unread"


def test_message_text_is_never_kept_for_non_transactions(app_main, client, phone):
    phone.send(json={"sender": "VM-HDFCBK", "body": "482913 is your OTP. Do not share."})
    phone.send(json={"sender": "Mom", "body": "Dinner at 8? I paid Rs 500 to the plumber"})
    phone.send(json={"sender": "", "body": ""})
    dump = json.dumps(list(app_main.webhook_events.find({})), default=str)
    for private in ("482913", "Dinner", "plumber", "Mom"):
        assert private not in dump
    events = client.get("/sms-webhook/debug", headers=phone.headers).json()
    assert events["count"] == 3  # every delivery belongs to its owner, so deletion covers it


def test_odd_phone_clock_does_not_lose_the_alert(phone):
    r = phone.send(json={"sender": "HDFCBK", "body": DEBIT, "timestamp": "24 Dec 2026 at 6:22 PM"})
    assert r.json()["stored"] is True


def test_unknown_link_is_refused(client):
    assert client.post("/sms-webhook/not-a-real-link", json={"body": DEBIT}).status_code == 401


# ── bank email ────────────────────────────────────────────────────────────────

HDFC_MAIL = """Dear Customer,

Rs.120.00 has been debited from account 4321 to VPA teastall@okaxis TEA STALL on 24-12-26.
Your UPI transaction reference number is 634512345679.

If you did not authorize this transaction, please report it immediately.
Never share your OTP, PIN or password with anyone.
Warm Regards,
HDFC Bank"""


def test_real_alert_survives_its_security_footer():
    txn = parse_bank_email(sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>", text=HDFC_MAIL, use_llm=False)
    assert (txn["type"], txn["amount"], txn["bank"]) == ("debit", 120.0, "HDFC Bank")
    assert "634512345679" in txn["raw_text"]
    assert "OTP" not in txn["raw_text"]


def test_sbi_is_recognised_from_its_domain():
    txn = parse_bank_email(
        sender="donotreply.sbiatm@alerts.sbi.co.in",
        text="Dear Customer, Rs 900.00 has been debited from your account XX4321 towards KSEB on 24-12-26.",
        use_llm=False,
    )
    assert txn["bank"] == "State Bank of India"


@pytest.mark.parametrize(
    "text",
    [
        "Your OTP is 482913 for a payment of Rs 500 at AMAZON using HDFC Bank card. Rs 500 will be debited.",
        "482913 is the OTP. Rs.500.00 to be paid at AMAZON on your HDFC Bank card.",
        "Rs.499 will be debited from your HDFC Bank account on 28-12-26 for NETFLIX.",
        "Get 10% off at our partner stores with HDFC Bank cards.",
    ],
)
def test_mail_that_is_not_a_payment_is_ignored(text):
    assert parse_bank_email(sender="alerts@hdfcbank.net", text=text, use_llm=False) is None


def _inbound(client, app_main, monkeypatch, address, mail):
    monkeypatch.setattr(app_main, "inbound_configured", lambda: True)
    monkeypatch.setattr(app_main, "RESEND_WEBHOOK_SECRET", "")
    monkeypatch.setattr("resend_inbound.RESEND_INBOUND_DOMAIN", "in.example.com")
    monkeypatch.setattr(app_main, "fetch_received_email", lambda _id: {"to": [address], **mail})
    return client.post(
        "/webhooks/resend-inbound",
        json={"type": "email.received", "data": {"email_id": "abcdef12-0000", "to": [address]}},
    )


def test_forwarded_mail_reaches_its_owner_though_addresses_are_lowercased(
    app_main, client, phone, monkeypatch
):
    address = f"{phone.account()['webhook_token'].lower()}@in.example.com"
    r = _inbound(client, app_main, monkeypatch, address, {"from": "alerts@hdfcbank.net", "text": HDFC_MAIL})
    assert r.status_code == 200 and r.json()["stored"] is True, r.text
    assert phone.account()["last_email_at"]
    assert phone.account()["last_seen_at"] is None  # email must not claim that SMS works


def test_gmail_forwarding_code_is_shown_to_the_owner(app_main, client, phone, monkeypatch):
    address = f"{phone.account()['webhook_token']}@in.example.com"
    mail = {
        "from": "Gmail Team <forwarding-noreply@google.com>",
        "subject": "(#573920184) Gmail Forwarding Confirmation - Receive Mail from someone@gmail.com",
        "text": "someone@gmail.com has requested to automatically forward mail to your email address. Confirmation code: 573920184",
    }
    assert _inbound(client, app_main, monkeypatch, address, mail).status_code == 200
    assert phone.account()["gmail_forward_code"] == "573920184"
