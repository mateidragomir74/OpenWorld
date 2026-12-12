"""Dataclasses shared by world, engine, sim and server. Fields beyond docs/CONTRACT.md have defaults."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Zone:
    id: str
    name: str
    kind: str  # "stage" | "bar" | "food" | "sponsor" | "viewpoint" | "gate"
    capacity: int
    terminals: list[str]
    camera_key: str | None
    base: float = 0.0  # background headcount: from the camera, or from the scenario
    delta: int = 0  # net moves caused by quests (sum over all zones is always 0)
    start: float = 0.0  # scenario starting headcount (reset target)
    shape: list = field(default_factory=list)  # map polygon for the UI


@dataclass
class Reward:
    kind: str  # "perk" | "status" | "access" | "merch"
    label: str
    cost: float  # lei per redemption, simulated
    funded_by: str  # "sponsor:<id>" | "venue:<zone_id>" | "organizer"


@dataclass
class Fan:
    id: str
    name: str
    kind: str  # "sim" | "phone" | "beacon" (a person of the festival feed, see docs/FEED.md)
    zone_id: str  # "" = on the field, in no zone (beacon fans only)
    tastes: list[str]
    reward_pref: dict[str, list[float]]  # reward kind -> [accepts+1, ignores+1]
    active_quest_id: str | None = None
    cooldown_until: float = 0.0
    level: int = 1
    party: int | None = None  # beacon fans: group of friends, offered and accepted together


@dataclass
class Quest:
    id: str
    kind: str  # "go" | "film"
    film_type: str | None  # "drop_your_clip" | "film_the_festival" | "dispersal_angle" | "first_set_crew"
    proof: str  # "tap" | "clip"
    source_zone: str
    dest_zone: str
    title: str
    body: str
    variants: dict[str, dict]  # taste -> {"title":..., "body":...}
    reward_tiers: list[Reward]
    tier_index: int
    slots: int
    time_limit_s: float  # how long a fan has after accepting
    offer_window_s: float  # how long the quest stays open after approval
    sponsor_id: str | None
    fee_per_visitor: float
    budget_cap: float
    spent: float
    status: str  # "draft" | "active" | "closed" | "rejected"
    closed_reason: str | None  # "filled" | "expired" | "source_cleared" | "dest_filling" | "budget"
    created_at: float
    approved_at: float | None
    offered_to: set[str]
    accepted: dict[str, float]  # fan_id -> accept time; completed fans stay, released fans are removed
    completed: dict[str, float]  # fan_id -> completion time
    drafted_by: str  # "template" | "llm"
    # --- additions to the contract (all defaulted) ---
    fee_per_clip: float = 0.0
    fee_earned: float = 0.0
    set_id: str | None = None  # timetable set behind a drop_your_clip / first_set_crew quest
    taste_filter: list[str] = field(default_factory=list)  # only fans with one of these tastes get offers
    audience: str = "narrow"  # "narrow" (tastes in variants) | "wide" (whole source zone)
    tier_at_accept: dict[str, int] = field(default_factory=dict)  # fan_id -> tier locked at accept
    released: set[str] = field(default_factory=set)  # fans whose slot was released
    offer_order: list[str] = field(default_factory=list)  # fan ids in the order they were offered
    slot_ceiling: int = 0  # ceiling computed at approval
    source_fill_at_approval: float | None = None
    dest_fill_at_approval: float | None = None
    dest_occupancy_at_approval: int | None = None
    next_escalation_at: float | None = None
    escalations: int = 0
    approved_by: str | None = None  # "organizer" | "autopilot"
    reason: str = ""  # one line on why this place and this payer (rules or model)
    option_id: str | None = None  # "<zone_id>:<sponsor_id or venue>"
    social_id: str | None = None  # id of the social team's quest in app/config/social.json (drafted_by "social")

    @property
    def reward(self) -> Reward:
        return self.reward_tiers[self.tier_index]

    @property
    def is_open(self) -> bool:
        return self.status in ("draft", "active")


def quest_public(q: Quest) -> dict:
    """JSON-ready summary. Everything here is simulated, so it is flagged."""
    r = q.reward
    return {
        "id": q.id,
        "kind": q.kind,
        "film_type": q.film_type,
        "proof": q.proof,
        "source_zone": q.source_zone,
        "dest_zone": q.dest_zone,
        "title": q.title,
        "body": q.body,
        "variants": q.variants,
        "reward": {"kind": r.kind, "label": r.label, "cost": r.cost, "funded_by": r.funded_by},
        "tiers": [{"kind": t.kind, "label": t.label, "cost": t.cost, "funded_by": t.funded_by} for t in q.reward_tiers],
        "tier_index": q.tier_index,
        "slots": q.slots,
        "slots_taken": len(q.accepted),
        "completed": len(q.completed),
        "offered": len(q.offered_to),
        "time_limit_s": q.time_limit_s,
        "offer_window_s": q.offer_window_s,
        "sponsor_id": q.sponsor_id,
        "fee_per_visitor": q.fee_per_visitor,
        "fee_per_clip": q.fee_per_clip,
        "budget_cap": q.budget_cap,
        "spent": q.spent,
        "status": q.status,
        "closed_reason": q.closed_reason,
        "created_at": q.created_at,
        "approved_at": q.approved_at,
        "approved_by": q.approved_by,
        "audience": q.audience,
        "set_id": q.set_id,
        "drafted_by": q.drafted_by,
        "reason": q.reason,
        "option_id": q.option_id,
        "social_id": q.social_id,
        "simulated": True,
    }
