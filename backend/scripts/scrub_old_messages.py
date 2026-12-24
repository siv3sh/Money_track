"""Remove message text that older versions kept.

Before December 2026, delivery logs stored the text of every message a phone sent,
one-time passwords included, and import learning stored narrations with no owner.
Nothing reads either any more. Transactions are not touched.

    python scripts/scrub_old_messages.py            # counts only, changes nothing
    python scripts/scrub_old_messages.py --apply    # do it
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LOG_FIELDS = ("body", "raw_preview", "error", "subject", "from", "to")


def scrub(db, *, apply: bool) -> dict[str, int]:
    logs = db["webhook_events"]
    with_text = {"$or": [{field: {"$exists": True}} for field in LOG_FIELDS]}
    ownerless = {"user_id": {"$exists": False}}
    counts = {"delivery logs with text": logs.count_documents(with_text)}
    if apply:
        logs.update_many(with_text, {"$unset": {field: "" for field in LOG_FIELDS}})
    for name in ("merchant_knowledge", "import_rag_examples"):
        counts[f"{name} without an owner"] = db[name].count_documents(ownerless)
        if apply:
            db[name].delete_many(ownerless)
    return counts


if __name__ == "__main__":
    from main import db

    run = "--apply" in sys.argv[1:]
    for label, count in scrub(db, apply=run).items():
        print(f"{'cleaned' if run else 'found'}: {count} {label}")
    if not run:
        print("Nothing changed. Run again with --apply to clean these.")
