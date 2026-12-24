"""Users, linked phone/bank accounts, password hashing, JWT auth."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from bson import ObjectId
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.collection import Collection

ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)
_bearer = HTTPBearer(auto_error=False)

_raw_jwt = os.getenv("JWT_SECRET", "").strip()
_env_name = (os.getenv("ENV") or os.getenv("APP_ENV") or "production").strip().lower()
_INSECURE = "dev-insecure-change-me"

_DEV_ENVS = {"development", "dev", "local", "test"}

if _raw_jwt and _raw_jwt not in {_INSECURE, "change-me-to-a-long-random-string"}:
    if len(_raw_jwt) < 32 and _env_name not in _DEV_ENVS:
        raise RuntimeError("JWT_SECRET must be at least 32 characters in production.")
    JWT_SECRET = _raw_jwt
elif _env_name in _DEV_ENVS:
    JWT_SECRET = _INSECURE
    print("WARNING: using insecure JWT_SECRET for local development only.")
else:
    # No fallback to API_KEY: that key is shared with phones and the cron job,
    # and anyone holding it could mint a login token for any account.
    raise RuntimeError(
        "JWT_SECRET must be set to a long random value in production "
        '(python -c "import secrets; print(secrets.token_urlsafe(48))").'
    )
JWT_ALG = "HS256"
JWT_DAYS = int(os.getenv("JWT_EXPIRE_DAYS", "14"))

USER_OWNED_COLLECTIONS = (
    "transactions",
    "webhook_events",
    "linked_accounts",
    "category_memory",
    "merchant_knowledge",
    "portfolio",
    "networth_snapshots",
    "liabilities",
    "credit_cards",
    "budgets",
    "import_events",
    "import_rag_examples",
    "sip_overrides",
    "transfer_suggestions",
    "monthly_reports",
    "user_learned_facts",
    "learn_question_events",
    "planning_goals",
    "advisor_memories",
    "advisor_chat_sessions",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_admin_user(doc: dict[str, Any] | None) -> bool:
    if not doc:
        return False
    admin = normalize_email(os.getenv("ADMIN_EMAIL") or os.getenv("SEED_USER_EMAIL") or "")
    if not admin:
        return False
    return normalize_email(str(doc.get("email") or "")) == admin


def create_access_token(*, user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": _now() + timedelta(days=JWT_DAYS),
        "iat": _now(),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Session expired — please log in again") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid session — please log in again") from exc


def token_is_revoked(payload: dict[str, Any], user: dict[str, Any]) -> bool:
    """True when the token was issued before the user's last password change/reset."""
    changed = user.get("password_changed_at")
    if not isinstance(changed, datetime):
        return False
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    try:
        iat = int(payload.get("iat"))
    except (TypeError, ValueError):
        return True
    return iat < int(changed.timestamp())


def serialize_user(doc: dict[str, Any]) -> dict[str, Any]:
    # Users who finished SMS setup before onboarding existed should not be forced
    # through Getting Started again.
    if "onboarding_completed" in doc:
        onboarding_completed = bool(doc.get("onboarding_completed"))
    else:
        onboarding_completed = bool(doc.get("setup_completed"))
    # Legacy accounts (no verification flags) are treated as already verified.
    email_verified = True if "email_verified" not in doc else bool(doc.get("email_verified"))
    phone_verified = True if "phone_verified" not in doc else bool(doc.get("phone_verified"))
    from billing import resolve_entitlement

    billing = resolve_entitlement(doc)
    return {
        "id": str(doc["_id"]),
        "email": doc.get("email"),
        "phone": doc.get("phone"),
        "email_verified": email_verified,
        "phone_verified": phone_verified,
        "created_at": doc["created_at"].isoformat()
        if isinstance(doc.get("created_at"), datetime)
        else doc.get("created_at"),
        "setup_completed": bool(doc.get("setup_completed")),
        "setup_platform": doc.get("setup_platform"),
        "onboarding_completed": onboarding_completed,
        "disabled": bool(doc.get("disabled")),
        "is_admin": is_admin_user(doc),
        "plan": billing.get("plan"),
        "entitled": billing.get("entitled"),
        "subscription_status": billing.get("subscription_status"),
        "trial_ends_at": billing.get("trial_ends_at"),
        "trial_active": billing.get("trial_active"),
        "billing_enabled": billing.get("billing_enabled"),
    }


def ensure_auth_indexes(users: Collection, linked_accounts: Collection) -> None:
    users.create_index("email", unique=True)
    users.create_index("phone", unique=True, sparse=True)
    linked_accounts.create_index("webhook_token", unique=True)
    linked_accounts.create_index([("user_id", 1), ("kind", 1), ("identifier", 1)], unique=True)
    linked_accounts.create_index("user_id")


def seed_user_from_env(users: Collection) -> dict[str, Any] | None:
    """Create the first user from SEED_USER_EMAIL / SEED_USER_PASSWORD if missing."""
    email = normalize_email(os.getenv("SEED_USER_EMAIL", ""))
    password = os.getenv("SEED_USER_PASSWORD", "")
    if not email or not password:
        return None
    existing = users.find_one({"email": email})
    if existing:
        return existing
    now = _now()
    doc = {
        "email": email,
        "password_hash": hash_password(password),
        "created_at": now,
        "updated_at": now,
        "setup_completed": False,
        "setup_platform": None,
        "onboarding_completed": False,
    }
    res = users.insert_one(doc)
    doc["_id"] = res.inserted_id
    print(f"Seeded user account for {email}")
    return doc


def register_user(
    users: Collection,
    email: str,
    password: str,
    *,
    phone: str | None = None,
) -> dict[str, Any]:
    """Create a self-service account. Raises HTTPException on conflict / validation."""
    email_n = normalize_email(email)
    if not email_n or "@" not in email_n:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if users.find_one({"email": email_n}):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    phone_n = (phone or "").strip() or None
    if phone_n and users.find_one({"phone": phone_n}):
        raise HTTPException(status_code=409, detail="An account with this phone already exists")
    now = _now()
    doc: dict[str, Any] = {
        "email": email_n,
        "password_hash": hash_password(password),
        "created_at": now,
        "updated_at": now,
        "setup_completed": False,
        "setup_platform": None,
        "onboarding_completed": False,
        "email_verified": False,
        "phone_verified": False,
    }
    if phone_n:
        doc["phone"] = phone_n
    from billing import apply_signup_trial

    apply_signup_trial(doc)
    try:
        res = users.insert_one(doc)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=409,
            detail="An account with this email or phone already exists",
        ) from exc
    doc["_id"] = res.inserted_id
    return doc


def get_primary_user(users: Collection) -> dict[str, Any] | None:
    email = normalize_email(os.getenv("SEED_USER_EMAIL", ""))
    if email:
        doc = users.find_one({"email": email})
        if doc:
            return doc
    return users.find_one(sort=[("created_at", 1)])


def migrate_assign_user_id(db, user_id: ObjectId) -> dict[str, int]:
    """Stamp existing docs missing user_id with the seeded owner."""
    counts: dict[str, int] = {}
    for name in USER_OWNED_COLLECTIONS:
        col = db[name]
        try:
            result = col.update_many(
                {"user_id": {"$exists": False}},
                {"$set": {"user_id": user_id}},
            )
            counts[name] = int(result.modified_count)
        except Exception as exc:  # noqa: BLE001
            print(f"Warning: user_id migrate skipped for {name}: {exc}")
            counts[name] = 0
    return counts


def ensure_default_linked_account(
    linked_accounts: Collection,
    *,
    user_id: ObjectId,
    label: str = "Primary phone",
) -> dict[str, Any]:
    existing = linked_accounts.find_one({"user_id": user_id})
    if existing:
        return existing
    now = _now()
    doc = {
        "user_id": user_id,
        "kind": "phone",
        "identifier": "primary",
        "label": label,
        "webhook_token": secrets.token_urlsafe(24),
        "linked_at": now,
        "last_seen_at": None,
        "active": True,
        "platform": None,
    }
    res = linked_accounts.insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def serialize_linked_account(
    doc: dict[str, Any],
    *,
    include_token: bool = False,
    webhook_base: str = "",
    inbound_domain: str = "",
) -> dict[str, Any]:
    token = doc.get("webhook_token") or ""
    out: dict[str, Any] = {
        "id": str(doc["_id"]),
        "kind": doc.get("kind") or "phone",
        "identifier": doc.get("identifier"),
        "label": doc.get("label"),
        "linked_at": doc["linked_at"].isoformat()
        if isinstance(doc.get("linked_at"), datetime)
        else doc.get("linked_at"),
        "last_seen_at": doc["last_seen_at"].isoformat()
        if isinstance(doc.get("last_seen_at"), datetime)
        else doc.get("last_seen_at"),
        "last_contact_at": _iso(doc.get("last_contact_at")),
        "last_result": doc.get("last_result"),
        "last_email_at": _iso(doc.get("last_email_at")),
        "active": bool(doc.get("active", True)),
        "platform": doc.get("platform"),
    }
    if include_token:
        out["webhook_token"] = token
        out["gmail_forward_code"] = doc.get("gmail_forward_code")
        base = webhook_base.rstrip("/")
        out["webhook_url"] = f"{base}/sms-webhook/{token}" if token else None
        out["email_webhook_url"] = f"{base}/email-webhook/{token}" if token else None
        domain = (inbound_domain or "").strip().lstrip("@").lower()
        out["inbound_email"] = f"{token}@{domain}" if token and domain else None
    else:
        out["webhook_url_hint"] = "Reveal in Accounts to copy your private SMS / email links"
    return out


def find_linked_by_token(linked_accounts: Collection, token: str) -> dict[str, Any] | None:
    token = (token or "").strip()
    if not token:
        return None
    return linked_accounts.find_one({"webhook_token": token, "active": {"$ne": False}})


def find_linked_by_inbound(linked_accounts: Collection, local_part: str) -> dict[str, Any] | None:
    """Match a forwarding address. Mail systems lowercase it, but link tokens are mixed case."""
    local_part = (local_part or "").strip()
    if not local_part:
        return None
    return linked_accounts.find_one(
        {
            "webhook_token": {"$regex": f"^{re.escape(local_part)}$", "$options": "i"},
            "active": {"$ne": False},
        }
    )


def authenticate_user(users: Collection, email: str, password: str) -> dict[str, Any]:
    email_n = normalize_email(email)
    doc = users.find_one({"email": email_n})
    if not doc or not verify_password(str(doc.get("password_hash") or ""), password):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    if doc.get("disabled"):
        raise HTTPException(status_code=403, detail="This account has been disabled")
    return doc


async def get_current_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> dict[str, Any]:
    users: Collection | None = getattr(request.app.state, "users", None)
    if users is None:
        raise HTTPException(status_code=503, detail="Auth not ready")
    token = None
    if creds and creds.scheme.lower() == "bearer":
        token = creds.credentials
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Please log in",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(token)
    try:
        uid = ObjectId(payload.get("sub"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid session") from exc
    doc = users.find_one({"_id": uid})
    if not doc:
        raise HTTPException(status_code=401, detail="Account not found — please log in again")
    if token_is_revoked(payload, doc):
        raise HTTPException(status_code=401, detail="Your password changed — please log in again")
    if doc.get("disabled"):
        raise HTTPException(status_code=403, detail="This account has been disabled")
    request.state.user = doc
    request.state.user_id = uid
    return doc


def user_match(user_id: ObjectId | None) -> dict[str, Any]:
    """Mongo filter for owner-scoped queries. Never returns unscoped {} when called with None — callers must require login first."""
    if user_id is None:
        raise ValueError("user_match requires an authenticated user_id")
    return {"user_id": user_id}


def _hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_password_reset_token(users: Collection, email: str) -> tuple[dict[str, Any], str] | None:
    """
    If the email exists and is not disabled, store a hashed reset token (1h TTL)
    and return (user_doc, raw_token). Returns None when the email is unknown
    (callers should still respond generically).
    """
    email_n = normalize_email(email)
    if not email_n:
        return None
    doc = users.find_one({"email": email_n})
    if not doc or doc.get("disabled"):
        return None
    raw = secrets.token_urlsafe(32)
    users.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "password_reset_token_hash": _hash_reset_token(raw),
                "password_reset_expires": _now() + timedelta(hours=1),
                "updated_at": _now(),
            }
        },
    )
    refreshed = users.find_one({"_id": doc["_id"]}) or doc
    return refreshed, raw


def reset_password_with_token(users: Collection, token: str, new_password: str) -> dict[str, Any]:
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    raw = (token or "").strip()
    if len(raw) < 20:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    token_hash = _hash_reset_token(raw)
    doc = users.find_one({"password_reset_token_hash": token_hash})
    if not doc:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    expires = doc.get("password_reset_expires")
    if not isinstance(expires, datetime):
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < _now():
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    users.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "updated_at": _now(),
                # Sessions issued before this second stop working (see token_is_revoked).
                "password_changed_at": _now().replace(microsecond=0),
            },
            "$unset": {
                "password_reset_token_hash": "",
                "password_reset_expires": "",
            },
        },
    )
    refreshed = users.find_one({"_id": doc["_id"]})
    return refreshed or doc


def change_password(
    users: Collection,
    user: dict[str, Any],
    *,
    current_password: str,
    new_password: str,
) -> dict[str, Any]:
    """Authenticated password change. Requires the current password."""
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters")
    if current_password == new_password:
        raise HTTPException(status_code=400, detail="New password must be different from the current one")
    if not verify_password(str(user.get("password_hash") or ""), current_password):
        raise HTTPException(status_code=401, detail="Current password is wrong")
    users.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "updated_at": _now(),
                # Sessions issued before this second stop working (see token_is_revoked).
                "password_changed_at": _now().replace(microsecond=0),
            },
            "$unset": {
                "password_reset_token_hash": "",
                "password_reset_expires": "",
            },
        },
    )
    refreshed = users.find_one({"_id": user["_id"]})
    return refreshed or user


def create_email_verify_token(users: Collection, user_id: ObjectId) -> str | None:
    """Store hashed email-verify token (48h) and return the raw token."""
    doc = users.find_one({"_id": user_id})
    if not doc or doc.get("disabled"):
        return None
    if doc.get("email_verified") is True:
        return None
    raw = secrets.token_urlsafe(32)
    users.update_one(
        {"_id": user_id},
        {
            "$set": {
                "email_verify_token_hash": _hash_reset_token(raw),
                "email_verify_expires": _now() + timedelta(hours=48),
                "updated_at": _now(),
            }
        },
    )
    return raw


def verify_email_with_token(users: Collection, token: str) -> dict[str, Any]:
    raw = (token or "").strip()
    if len(raw) < 20:
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    token_hash = _hash_reset_token(raw)
    doc = users.find_one({"email_verify_token_hash": token_hash})
    if not doc:
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    expires = doc.get("email_verify_expires")
    if not isinstance(expires, datetime):
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < _now():
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    users.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {"email_verified": True, "updated_at": _now()},
            "$unset": {
                "email_verify_token_hash": "",
                "email_verify_expires": "",
            },
        },
    )
    refreshed = users.find_one({"_id": doc["_id"]})
    return refreshed or doc


def purge_user_owned_data(db, user_id: ObjectId) -> dict[str, int]:
    """Delete all tenant-owned collections + per-user app_settings docs for user_id."""
    deleted: dict[str, int] = {}
    for name in USER_OWNED_COLLECTIONS:
        try:
            deleted[name] = int(db[name].delete_many({"user_id": user_id}).deleted_count)
        except Exception as exc:  # noqa: BLE001
            deleted[name] = 0
            print(f"Warning: purge skipped {name}: {exc}")
    # Per-user settings ids look like allocation:{ObjectId}
    try:
        uid_s = str(user_id)
        deleted["app_settings"] = int(
            db["app_settings"]
            .delete_many(
                {
                    "$or": [
                        {"user_id": user_id},
                        {"_id": {"$regex": f":{uid_s}$"}},
                    ]
                }
            )
            .deleted_count
        )
    except Exception as exc:  # noqa: BLE001
        deleted["app_settings"] = 0
        print(f"Warning: purge skipped app_settings: {exc}")
    return deleted
