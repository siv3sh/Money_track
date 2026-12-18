# Tally

Your UPI/SMS ledger that doesn’t lie: capture bank/UPI SMS from your phone, parse debit/credit with `parser.py`, store per-user data, and show a private Dashboard / Spending / Transactions loop.

Not financial advice.

**Branches:** `main` = customer product (SMS ledger only). `dev` = full lab with Wealth, Advisor, AI, Cash Flow, and Reports.

**Live:** [tally.nuential.com](https://tally.nuential.com) · Marketing landing at `/`, app at `/dashboard` after signup.

```
Phone SMS → POST /sms-webhook (per-device token) → parser.py → Supabase
                                                              ↓
                                                     React dashboard
```

## Project layout

```
money_track/
├── backend/
│   ├── main.py           # FastAPI (extends your working webhook + queries)
│   ├── parser.py         # Your tested SMS → Transaction parser (do not rewrite)
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .env.example
├── frontend/             # Vite + React + TypeScript + Tailwind
├── docker-compose.yml
└── README.md
```

## 1. Database (Supabase Postgres)

1. Open your Supabase project → **Connect** → copy the **Session pooler** URI (port 5432, IPv4-friendly for Render).
2. Put it in `backend/.env` as `DATABASE_URL`.
3. Tables live in the isolated `money_track` schema (`docs` JSONB store). Existing `public` tables are not used.

To copy data from MongoDB Atlas:

```bash
cd backend
python scripts/migrate_mongo_to_supabase.py --dump /tmp/money_track_dump.json
DATABASE_URL='postgresql://...' python scripts/migrate_mongo_to_supabase.py --load /tmp/money_track_dump.json --replace
```

MongoDB remains a fallback if `DATABASE_URL` is unset and `MONGO_URI` is set.

Local Mongo alternative:

```bash
docker compose up -d mongo
# MONGO_URI=mongodb://localhost:27017
```

## 2. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set DATABASE_URL + API_KEY
uvicorn main:app --reload --port 8000
```

Docs: http://localhost:8000/docs

Tests (no database needed; API tests use an in-memory Mongo):

```bash
pip install -r requirements-dev.txt
ENV=test python -m pytest -q
```

| Method | Path | Auth | Notes |
|--------|------|------|-------|
| `POST` | `/sms-webhook` | `X-API-Key` | `{ sender, body, timestamp? }` — `timestamp` is epoch millis |
| `GET` | `/transactions` | — | `limit`, `skip`, `card_type`, `bank`, `type`, `date_from`, `date_to`, `sort`, `order` |
| `DELETE` | `/transactions/{id}` | — | Remove a mis-parsed row |
| `GET` | `/summary` | — | Totals + this/last month |
| `GET` | `/summary/monthly` | — | Monthly debit/credit for charts |
| `GET` | `/summary/merchants` | — | Top debit merchants |

### Quick webhook test

```bash
curl -X POST http://localhost:8000/sms-webhook \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_API_KEY" \
  -d '{
    "sender": "HDFCBK",
    "body": "Rs.500.00 debited from a/c XX1234 at AMAZON on 23-07-26. Avl Bal Rs.12,345.00"
  }'
```

## 3. Frontend

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open http://localhost:5173 — summary header, monthly chart, merchant spend, filterable table, dark mode.

## 4. iOS Shortcuts

One Personal Automation per bank sender:

1. Trigger: **Message** from that sender (e.g. `VM-HDFCBK` — map sender IDs in `parser.BANK_SENDER_MAP` if needed).
2. Action: **Get Contents of URL**
   - URL: `https://YOUR-BACKEND/sms-webhook`
   - Method: `POST`
   - Headers: `Content-Type: application/json`, `X-API-Key: <API_KEY>`
   - JSON body: `{ "sender": "HDFCBK", "body": "<Message Text>" }`  
     Optionally include `"timestamp": <epoch millis>`.
3. Turn **Ask Before Running** off.

Use ngrok/Cloudflare Tunnel while developing against a laptop.

> Note: `BANK_SENDER_MAP` keys are exact (`HDFCBK`, `SBIINB`, …). If Shortcuts sends `VM-HDFCBK`, either pass the bare bank id as `sender`, or extend the map in `parser.py`.

## 5. Deploy

### Backend on Render (Docker)

Repo root includes a `Dockerfile` and `render.yaml` so Render can build without setting a subdirectory.

1. New **Web Service** → connect `siv3sh/Money_track`
2. Runtime: **Docker** (Dockerfile at repo root is auto-detected)
3. Set env vars: `DATABASE_URL` (Supabase session pooler URI), `API_KEY`, `CORS_ORIGINS` (include your Vercel URL)
4. Health check path: `/health`

Or use Blueprint: Render → **New Blueprint** → select this repo (`render.yaml`).

Alternatively (no Docker): Root Directory = `backend`, start command  
`uvicorn main:app --host 0.0.0.0 --port $PORT`

### Frontend on Vercel

- Root Directory: `frontend`
- Env: `VITE_API_URL=https://your-render-service.onrender.com`

```bash
export API_KEY=dev-local-api-key
docker compose up --build   # mongo + backend
```

## Transaction shape (`parser.Transaction`)

| Field | Type | Notes |
|-------|------|--------|
| `type` | `debit` \| `credit` | |
| `amount` | float | |
| `account_last4` | str \| null | |
| `card_type` | `credit_card` \| `debit_card` \| `upi` \| `bank_account` \| null | |
| `merchant` | str \| null | Or UPI VPA |
| `balance` | float \| null | |
| `bank` | str \| null | From sender map |
| `raw_text` | str | Original SMS |

Stored documents also include `sender`, `received_at`, and `_id`.
