"""Message shapes Indian banks commonly send, checked without any AI fallback.

The samples are typical layouts with made-up names and numbers, not real customer messages.
Add a line here whenever a real alert is misread.
"""

import pytest

import parser
from parser import parse_sms

CASES = [
("VM-HDFCBK","Sent Rs.250.00\nFrom HDFC Bank A/C *1234\nTo SWIGGY\nOn 24/12/26\nRef 634512345678\nNot You?\nCall 18002586161/SMS BLOCK UPI to 7308080808",("debit",250)),
("VM-HDFCBK","Credit Alert!\nRs.500.00 credited to HDFC Bank A/c XX1234 on 24-12-26 from VPA ravi@okicici (UPI 634512345678)",("credit",500)),
("AD-HDFCBK-S","Spent Rs.499 On HDFC Bank Card 1234 At AMAZON On 2026-12-24:18:22:11.Not You? To Block+Reissue Call 18002586161",("debit",499)),
("HDFCBK","UPDATE: INR 12,000.00 debited from HDFC Bank XX1234 on 24-DEC-26. Info: ACH D- INDIAN CLEARING CORP-X1Y2. Avl bal:INR 45,678.90",("debit",12000)),
("JD-SBIUPI","Dear UPI user A/C X1234 debited by 250.0 on date 24Dec26 trf to SWIGGY Refno 634512345678. If not u? call 1800111109. -SBI",("debit",250)),
("JD-SBIUPI-S","Dear UPI user A/C X1234 debited by 1250.00 on date 24Dec26 trf to RAVI KUMAR Refno 634512345678 If not u? call-1800111109 for other services-18001234-SBI",("debit",1250)),
("VM-SBIUPI","Dear SBI User, your A/c X1234-credited by Rs.500 on 24Dec26 transfer from RAVI KUMAR Ref No 634512345678 -SBI",("credit",500)),
("VM-SBICRD","Rs.1,299.00 spent on your SBI Credit Card ending 4321 at FLIPKART on 24/12/26. Trxn. not done by you? Report at https://sbicard.com/Dispute",("debit",1299)),
("AX-ICICIT-S","ICICI Bank Acct XX123 debited for Rs 240.50 on 24-Dec-26; SWIGGY credited. UPI:634512345678. Call 18002662 for dispute. SMS BLOCK 123 to 9215676766.",("debit",240.5)),
("AX-ICICIT-S","Dear Customer, Acct XX123 is credited with Rs 500.00 on 24-Dec-26 from RAVI KUMAR. UPI:634512345678-ICICI Bank.",("credit",500)),
("ICICIT","INR 2,411.00 spent using ICICI Bank Card XX4001 on 25-Jul-26 on WEFIVE HYPERMAR. Avl Limit: INR 1,31,260.41. If not you, call 1800 2662/SMS BLOCK 4001 to 9215676766",("debit",2411)),
("AX-AXISBK-S","INR 250.00 debited\nA/c no. XX1234\n24-12-26, 18:22:11\nUPI/P2M/634512345678/SWIGGY\nNot you? SMS BLOCKUPI Cust ID to 919951860002\nAxis Bank",("debit",250)),
("AXISBK","INR 5000.00 credited\nA/c no. XX1234\n24-12-26, 18:22:11 IST\nUPI/P2A/634512345678/RAVI KUM/SBI/\nAxis Bank",("credit",5000)),
("AXISBK","Spent\nCard no. XX9876\nINR 3499\n24-12-26 18:22:11\nFLIPKART\nAvl Lmt INR 96501\nSMS BLOCK 9876 to 919951860002, if not you - Axis Bank",("debit",3499)),
("VM-KOTAKB","Sent Rs.250.00 from Kotak Bank AC X1234 to swiggy@axb on 24-12-26.UPI Ref 634512345678. Not you, https://kotak.com/KBANKT/Fraud",("debit",250)),
("VM-KOTAKB","Received Rs.500.00 in your Kotak Bank AC X1234 from ravi@okaxis on 24-12-26.UPI Ref:634512345678.",("credit",500)),
("AD-FEDBNK","Rs 250.00 debited via UPI on 24-12-2026 18:22:11 to VPA swiggy@axb.Ref No 634512345678.Small txns?Use UPI Lite!-Federal Bank",("debit",250)),
("AD-FEDBNK","RAVI KUMAR, you've received INR 500.00 in your Account XXXXXXXX1234. Woohoo! It was sent by 0123 on December 24, 2026. -Federal Bank",("credit",500)),
("BP-SIBSMS","UPI DEBIT:Rs.250.00 from A/c X1234 on 24-12-26 18:22:11.RRN:634512345678.Bal:Rs.1200.50.Not you? Call 18004251809 -South Indian Bank",("debit",250)),
("HDFCBK","Rs.10,000 withdrawn from HDFC Bank Card x1234 at ATM KOCHI on 24-12-26. Avl bal Rs.35,000. Not you? Call 18002586161",("debit",10000)),
# Money that has not moved: must never reach the ledger
("VM-HDFCBK","123456 is OTP for txn of INR 500.00 at AMAZON on HDFC Bank card ending 1234. Do not share.",None),
("VM-HDFCBK","SWIGGY has requested money from you on UPI. On approving the request, Rs.250.00 will be debited from your HDFC Bank A/c XX1234",None),
("AX-ICICIT","Dear Customer, your Acct XX123 will be debited with Rs 499.00 on 28-Dec-26 towards NETFLIX for AutoPay, RRN 634512345678-ICICI Bank.",None),
("HDFCBK","E-Mandate! Rs.499.00 will be deducted on 28/12/26 For NETFLIX mandate UMN abc@hdfcbank Maintain Balance -HDFC Bank",None),
("AXISBK","Your transaction of INR 500.00 at AMAZON on Axis Bank Card XX9876 has been declined due to insufficient funds.",None),
("SBIINB","Your UPI txn of Rs.250.00 to SWIGGY from A/c X1234 has failed. If amount debited, it will be reversed. -SBI",None),
("KOTAKB","Payment due: Rs.4,500 on your Kotak Credit Card x4321 due by 28-Dec-26. Pay now",None),
("HDFCBK","Your HDFC Bank A/c XX1234 balance is Rs.12,345.00 as on 24-12-26",None),
("Mom","Did you pay Rs 500 to the milkman? He says he received it",None),
("AMAZON","Refund of Rs.500 for your order is credited to your HDFC Bank card in 5 days",None),
("JD-SBIUPI","Dear Customer, a UPI mandate of Rs.199 is created towards SPOTIFY from A/c X1234. -SBI",None),
]


@pytest.mark.parametrize("sender,body,expected", CASES)
def test_bank_message(sender, body, expected):
    txn = parse_sms(sender, body, use_llm=False)
    assert ((txn["type"], txn["amount"]) if txn else None) == expected


@pytest.mark.parametrize(
    "body,merchant",
    [
        ("ICICI Bank Acct XX123 debited for Rs 240.50 on 24-Dec-26; SWIGGY credited. UPI:634512345678.", "SWIGGY"),
        ("INR 250.00 debited\nA/c no. XX1234\nUPI/P2M/634512345678/SWIGGY\nAxis Bank", "SWIGGY"),
        ("UPDATE: INR 12,000.00 debited from HDFC Bank XX4321 on 24-DEC-26. Info: ACH D- INDIAN CLEARING CORP-X1", "INDIAN CLEARING CORP"),
        ("Rs.500.00 credited to HDFC Bank A/c XX4321 on 24-12-26 from VPA ravi@okicici (UPI 634512345678)", "ravi@okicici"),
    ],
)
def test_merchant_is_the_other_party_not_the_bank(body, merchant):
    assert parse_sms("BANK", body, use_llm=False)["merchant"] == merchant


def test_amount_matching_reference_tail_is_kept_for_sbi():
    # The reference ends in the same digits as the amount.
    body = "Dear UPI user A/C X1234 debited by 250.0 on date 24Dec26 trf to SWIGGY Refno 634512345250 -SBI"
    assert parse_sms("SBIUPI", body, use_llm=False)["amount"] == 250.0


def test_settled_debit_that_mentions_the_next_one_is_kept():
    body = "Rs.499.00 debited from HDFC Bank A/c XX4321 for NETFLIX. Next payment will be debited on 24-01-27"
    assert parse_sms("HDFCBK", body, use_llm=False)["amount"] == 499.0


def test_personal_text_never_reaches_the_ai_provider(monkeypatch):
    def boom():
        raise AssertionError("AI provider called for a personal message")

    monkeypatch.setattr(parser, "get_provider", boom)
    assert parse_sms("Mom", "Did you pay Rs 500 to the milkman? Call me at 6") is None
