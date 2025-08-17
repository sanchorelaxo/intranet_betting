from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


Status = Literal["open", "closed", "resolved"]
ResolveMethod = Literal["admin", "community"]


class User(BaseModel):
    id: str
    username: str
    pin_hash: str
    balance: int = 0
    is_admin: bool = False
    created_at: str


class Session(BaseModel):
    token: str
    user_id: str
    created_at: str


class Bet(BaseModel):
    bet_id: str
    user_id: str
    outcome: str
    amount: int
    placed_at: str
    payout: Optional[int] = None


class Vote(BaseModel):
    user_id: str
    outcome: str
    voted_at: str


class ResolvedInfo(BaseModel):
    winning_outcome: str
    resolved_at: str
    resolved_by: str  # user id or "system"
    method: ResolveMethod


class Market(BaseModel):
    id: int
    title: str
    description: str
    outcomes: List[str]
    created_by: str
    created_at: str
    close_at: Optional[str] = None
    status: Status = "open"
    pools: Dict[str, int] = Field(default_factory=dict)
    bets: List[Bet] = Field(default_factory=list)
    votes: List[Vote] = Field(default_factory=list)
    resolved: Optional[ResolvedInfo] = None
