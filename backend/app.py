from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from pydantic import BaseModel, Field

from .auth import authenticate, create_user, now_iso, require_admin, require_user
from .models import Market
from .storage import markets_store, next_market_id, users_store


app = FastAPI(title="Local Polymarket", version="0.1.0")

# If you prefer same-origin only, you can remove CORS. Keeping minimal permissive for LAN testing.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static web UI at /web and serve index at /

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
app.mount("/web", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

@app.get("/")
def root_index():
    index = WEB_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=500, detail="index.html missing")
    return FileResponse(str(index))

@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------- Schemas ----------
class RegisterRequest(BaseModel):
    username: str
    pin: str


class LoginRequest(BaseModel):
    username: str
    pin: str


class MarketCreateRequest(BaseModel):
    title: str
    description: str = ""
    outcomes: List[str] = Field(..., min_items=2)
    close_at: Optional[str] = None  # ISO datetime (UTC)


class BetRequest(BaseModel):
    outcome: str
    amount: int


class VoteRequest(BaseModel):
    outcome: str


class ResolveRequest(BaseModel):
    winning_outcome: str
    method: str = "admin"  # or "community"


# ---------- Helpers ----------

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        s = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(s)
    except Exception:
        return None


def get_market_or_404(market_id: int) -> Dict:
    data = markets_store.read()
    for m in data.get("markets", []):
        if m["id"] == market_id:
            # auto-close if past close_at
            close_at = parse_iso(m.get("close_at"))
            if m.get("status") == "open" and close_at and utcnow() > close_at:
                m["status"] = "closed"
                markets_store.write(data)
            return m
    raise HTTPException(status_code=404, detail="market not found")


# ---------- Auth ----------
@app.post("/api/auth/register")
def api_register(body: RegisterRequest):
    user = create_user(body.username, body.pin)
    # auto-login on register
    session = authenticate(body.username, body.pin)
    return session


@app.post("/api/auth/login")
def api_login(body: LoginRequest):
    return authenticate(body.username, body.pin)


@app.get("/api/me")
def api_me(user: Dict = Depends(require_user)):
    return {"user": user}


# ---------- Markets ----------
@app.post("/api/markets")
def create_market(body: MarketCreateRequest, user: Dict = Depends(require_user)):
    outcomes = [o.strip() for o in body.outcomes if o.strip()]
    if len(outcomes) < 2:
        raise HTTPException(status_code=400, detail="at least two outcomes required")

    market = {
        "id": next_market_id(),
        "title": body.title.strip(),
        "description": body.description.strip(),
        "outcomes": outcomes,
        "created_by": user["id"],
        "created_at": now_iso(),
        "close_at": body.close_at,
        "status": "open",
        "pools": {o: 0 for o in outcomes},
        "bets": [],
        "votes": [],
        "resolved": None,
    }

    def updater(d):
        markets = d.get("markets", [])
        return {**d, "markets": markets + [market]}

    markets_store.update(updater)
    return market


@app.get("/api/markets")
def list_markets():
    markets_data = markets_store.read()
    users_data = users_store.read()
    
    # Create a mapping of user IDs to usernames
    user_id_to_name = {}
    for user in users_data.get("users", []):
        user_id_to_name[user["id"]] = user["username"]
    
    # Add username to each bet
    markets = []
    for market in markets_data.get("markets", []):
        enriched_market = market.copy()
        if "bets" in enriched_market:
            enriched_bets = []
            for bet in enriched_market["bets"]:
                enriched_bet = bet.copy()
                enriched_bet["username"] = user_id_to_name.get(bet["user_id"], "Unknown")
                enriched_bets.append(enriched_bet)
            enriched_market["bets"] = enriched_bets
        markets.append(enriched_market)
    
    return {"markets": markets}


@app.get("/api/markets/{market_id}")
def get_market(market_id: int):
    market = get_market_or_404(market_id)
    
    # Add username to each bet
    if "bets" in market:
        users_data = users_store.read()
        user_id_to_name = {}
        for user in users_data.get("users", []):
            user_id_to_name[user["id"]] = user["username"]
        
        enriched_bets = []
        for bet in market["bets"]:
            enriched_bet = bet.copy()
            enriched_bet["username"] = user_id_to_name.get(bet["user_id"], "Unknown")
            enriched_bets.append(enriched_bet)
        market["bets"] = enriched_bets
    
    return market


# ---------- Betting ----------
@app.post("/api/markets/{market_id}/bet")
def place_bet(market_id: int, body: BetRequest, user: Dict = Depends(require_user)):
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be positive")

    # fetch market & users data under lock using update
    def updater(d):
        users = users_store.read()
        # Find this user
        this_user = None
        for u in users.get("users", []):
            if u["id"] == user["id"]:
                this_user = u
                break
        if not this_user:
            raise HTTPException(status_code=401, detail="user not found")
        if this_user["balance"] < body.amount:
            raise HTTPException(status_code=400, detail="insufficient balance")

        md = markets_store.read()
        market = None
        for m in md.get("markets", []):
            if m["id"] == market_id:
                market = m
                break
        if not market:
            raise HTTPException(status_code=404, detail="market not found")

        if market["status"] != "open":
            raise HTTPException(status_code=400, detail="market not open for betting")
        if body.outcome not in market["outcomes"]:
            raise HTTPException(status_code=400, detail="invalid outcome")

        # auto close by time
        close_at = parse_iso(market.get("close_at"))
        if close_at and utcnow() > close_at:
            market["status"] = "closed"
            markets_store.write(md)
            raise HTTPException(status_code=400, detail="market closed")

        # deduct & add bet
        this_user["balance"] -= body.amount
        for i, u in enumerate(users.get("users", [])):
            if u["id"] == this_user["id"]:
                users["users"][i] = this_user
                break
        users_store.write(users)

        bet = {
            "bet_id": f"{market_id}-{len(market['bets'])+1}",
            "user_id": user["id"],
            "outcome": body.outcome,
            "amount": int(body.amount),
            "placed_at": now_iso(),
            "payout": None,
        }
        market["bets"].append(bet)
        market["pools"][body.outcome] = market["pools"].get(body.outcome, 0) + int(body.amount)

        markets_store.write(md)
        return {"bet": bet, "balance": this_user["balance"], "market": market}

    return updater({})


# ---------- Voting ----------
@app.post("/api/markets/{market_id}/vote")
def vote_outcome(market_id: int, body: VoteRequest, user: Dict = Depends(require_user)):
    md = markets_store.read()
    market = None
    for m in md.get("markets", []):
        if m["id"] == market_id:
            market = m
            break
    if not market:
        raise HTTPException(status_code=404, detail="market not found")
    if body.outcome not in market["outcomes"]:
        raise HTTPException(status_code=400, detail="invalid outcome")
    if market.get("status") == "resolved":
        raise HTTPException(status_code=400, detail="market already resolved")

    # replace or add vote
    replaced = False
    for i, v in enumerate(market.get("votes", [])):
        if v["user_id"] == user["id"]:
            market["votes"][i] = {"user_id": user["id"], "outcome": body.outcome, "voted_at": now_iso()}
            replaced = True
            break
    if not replaced:
        market["votes"].append({"user_id": user["id"], "outcome": body.outcome, "voted_at": now_iso()})

    markets_store.write(md)
    return {"votes": market["votes"]}


# ---------- Resolution & Payouts ----------
FEE_BPS = 0  # fee in basis points (0 for now)
MIN_QUORUM = 3
SUPERMAJORITY = 0.6


def settle_market(market: Dict) -> Dict:
    if market.get("status") == "resolved":
        return market
    total_pool = sum(market.get("pools", {}).values())
    winning = market["resolved"]["winning_outcome"]
    win_pool = market["pools"].get(winning, 0)

    md_users = users_store.read()
    users = md_users.get("users", [])

    if win_pool <= 0:
        # No winners: refund all bets proportionally to their own stakes (i.e., full refund)
        for bet in market.get("bets", []):
            if bet["payout"] is None:
                # refund full amount
                for u in users:
                    if u["id"] == bet["user_id"]:
                        u["balance"] += bet["amount"]
                        bet["payout"] = bet["amount"]
                        break
        users_store.write({"users": users})
        return market

    payout_pool = math.floor(total_pool * (1 - FEE_BPS / 10000))
    # Credit winners
    for bet in market.get("bets", []):
        if bet["payout"] is not None:
            continue
        if bet["outcome"] != winning:
            bet["payout"] = 0
            continue
        share = bet["amount"] / win_pool
        amount = int(math.floor(payout_pool * share))
        for u in users:
            if u["id"] == bet["user_id"]:
                u["balance"] += amount
                bet["payout"] = amount
                break

    users_store.write({"users": users})
    return market


@app.post("/api/markets/{market_id}/resolve")
def resolve_admin(market_id: int, body: ResolveRequest, admin: Dict = Depends(require_admin)):
    md = markets_store.read()
    market = None
    for m in md.get("markets", []):
        if m["id"] == market_id:
            market = m
            break
    if not market:
        raise HTTPException(status_code=404, detail="market not found")
    if market.get("status") == "resolved":
        return market
    if body.winning_outcome not in market["outcomes"]:
        raise HTTPException(status_code=400, detail="invalid outcome")

    market["status"] = "resolved"
    market["resolved"] = {
        "winning_outcome": body.winning_outcome,
        "resolved_at": now_iso(),
        "resolved_by": admin["id"],
        "method": body.method,
    }
    market = settle_market(market)
    markets_store.write(md)
    return market


@app.post("/api/markets/{market_id}/resolve_by_votes")
def resolve_by_votes(market_id: int, user: Dict = Depends(require_user)):
    md = markets_store.read()
    market = None
    for m in md.get("markets", []):
        if m["id"] == market_id:
            market = m
            break
    if not market:
        raise HTTPException(status_code=404, detail="market not found")
    if market.get("status") == "resolved":
        return market

    votes = market.get("votes", [])
    if len(votes) < MIN_QUORUM:
        raise HTTPException(status_code=400, detail="not enough votes to resolve")

    counts: Dict[str, int] = {o: 0 for o in market["outcomes"]}
    for v in votes:
        if v["outcome"] in counts:
            counts[v["outcome"]] += 1
    total = sum(counts.values())
    winner, win_count = max(counts.items(), key=lambda kv: kv[1])
    if total == 0 or win_count / total < SUPERMAJORITY:
        raise HTTPException(status_code=400, detail="no supermajority to resolve")

    market["status"] = "resolved"
    market["resolved"] = {
        "winning_outcome": winner,
        "resolved_at": now_iso(),
        "resolved_by": "community",
        "method": "community",
    }
    market = settle_market(market)
    markets_store.write(md)
    return market


# ---------- Betting Central ----------
@app.get("/api/betting-central")
def api_betting_central(user: Dict = Depends(require_user)):
    markets_data = markets_store.read()
    users_data = users_store.read()
    
    # Create a mapping of user IDs to usernames for display
    user_id_to_name = {}
    for user_obj in users_data.get("users", []):
        user_id_to_name[user_obj["id"]] = user_obj["username"]
    
    # Calculate total bets and collections
    total_bets = 0
    total_collected = 0
    user_bets = {}
    user_collections = {}
    
    # Initialize user tracking with usernames
    for user_obj in users_data.get("users", []):
        username = user_obj["username"]
        user_bets[username] = 0
        user_collections[username] = 0
    
    # Aggregate bet data
    markets = markets_data.get("markets", [])
    for market in markets:
        for bet in market.get("bets", []):
            user_id = bet["user_id"]
            username = user_id_to_name.get(user_id, "Unknown")
            amount = bet["amount"]
            
            total_bets += amount
            user_bets[username] = user_bets.get(username, 0) + amount
            
            # If market is resolved, count as collected
            if market.get("resolved"):
                total_collected += amount
                user_collections[username] = user_collections.get(username, 0) + amount
    
    # Calculate collection percentages
    collection_percentages = {}
    for username in user_bets:
        if user_bets[username] > 0:
            collection_percentages[username] = (user_collections.get(username, 0) / user_bets[username]) * 100
        else:
            collection_percentages[username] = 0
    
    # Prepare market details with bet information
    market_details = []
    for market in markets:
        market_bets = market.get("bets", [])
        bet_details = []
        
        for bet in market_bets:
            user_id = bet["user_id"]
            username = user_id_to_name.get(user_id, "Unknown")
            
            bet_details.append({
                "user": username,
                "outcome": bet["outcome"],
                "amount": bet["amount"],
                "timestamp": bet["placed_at"]
            })
        
        market_details.append({
            "id": market["id"],
            "title": market["title"],
            "resolved": market.get("resolved") is not None,
            "bets": bet_details
        })
    
    return {
        "total_bets": total_bets,
        "total_collected": total_collected,
        "collection_percentage": (total_collected / total_bets * 100) if total_bets > 0 else 0,
        "user_bets": user_bets,
        "user_collections": user_collections,
        "collection_percentages": collection_percentages,
        "markets": market_details
    }
