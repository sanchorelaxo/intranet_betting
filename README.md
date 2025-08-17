# Local Polymarket (Intranet)

All project files for the local prediction market will live under this directory.

- Scope: lightweight FastAPI backend + PWA frontend
- Storage: JSON files with file locking (no external DB)
- Deployment: run locally on Ubuntu laptop, accessible over LAN (residential intranet)

## Run locally

Prereqs: Python 3.10+

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r local_polymarket/requirements.txt
uvicorn local_polymarket.backend.app:app --reload --host 0.0.0.0 --port 8000
```

Open in your browser (desktop or phone on the same LAN):
- http://localhost:8000/
- Or http://<your-laptop-LAN-IP>:8000/

## Features

- Anyone can register with username + PIN (first user is admin)
- Create markets with multiple outcomes and optional close time
- Bet with an initial demo balance (config via env LP_INITIAL_BALANCE)
- Community voting; resolve by admin or by supermajority votes
- Pari-mutuel payouts from the total pool to winners; refunds if no winners
- Admin summary: counts and TVL

## Project layout

- `backend/`
  - `app.py` — FastAPI server and endpoints
  - `auth.py` — simple username+PIN auth with bearer token sessions
  - `models.py` — pydantic models
  - `storage.py` — JSON file storage with file locks (data under `backend/data/`)
- `web/` — Minimal responsive UI (Bootstrap), talks to `/api/*`
- `requirements.txt` — runtime dependencies

## Environment variables

- `LP_SECURITY_SALT` — optional, salts PIN hashing (default: local-polymarket-salt)
- `LP_INITIAL_BALANCE` — starting balance per new user (default: 1000)

## Notes

- Designed for small intranet usage; JSON storage is simple and human-readable.
- No external DB; backup by copying `local_polymarket/backend/data/*.json`.
