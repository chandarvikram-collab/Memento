"""Message contract between the agents. Agree on this file before changing it."""
from typing import Optional
from uagents import Model


# Router -> Memory Store
class AddEvent(Model):
    request_id: str
    text: str                       # what happened, in plain words
    source: str = "user_said"       # user_said | user_confirmed | scene | caregiver | inferred
    confidence: str = "high"        # high | medium | low
    who: Optional[str] = None
    event_type: Optional[str] = None


class CorrectEvent(Model):
    request_id: str
    text: str                       # e.g. "Actually it's 5:30"
    source: str = "user_said"


class ConfirmEvent(Model):
    request_id: str
    item: str                       # watch-list item being clarified, e.g. "ID"
    answer: str                     # the user's answer, e.g. "back pocket"


class EventAck(Model):
    request_id: str
    message: str


# Memory Store -> Router (uncertainty resolution)
class ClarifyRequest(Model):
    item: str
    question: str


# Agentic Search <-> Memory Store
class SnapshotRequest(Model):
    request_id: str


class ResetMemory(Model):
    """Router -> Memory Store: clear the memory (demo page "Reset demo"). Only trusted Routers may send it."""
    request_id: str


class ResetDone(Model):
    request_id: str
    cleared: int                    # number of events removed


class Snapshot(Model):
    request_id: str
    events: list
    identity: dict


# Router -> Agentic Search -> Router
class SearchQuery(Model):
    request_id: str
    question: str


class SearchAnswer(Model):
    request_id: str
    answer: str
    steps: list
    confidence: str
    needs_clarification: bool = False


# Router -> Access Guard -> Router
class AccessCheck(Model):
    request_id: str
    requester: str                  # e.g. "user", "caregiver", "friend"
    data_type: str                  # e.g. "pills", "meals", "conversation", "location", "all"
    text: Optional[str] = None      # optional text to redact for this requester


class AccessDecision(Model):
    request_id: str
    allowed: bool
    reason: str
    redacted_text: Optional[str] = None


# Router -> Data Minimizer -> Router
class MinimizeRequest(Model):
    request_id: str
    text: Optional[str] = None
    image_url: Optional[str] = None  # or data: URL
    detail: str = "standard"         # minimal | standard | detailed


class MinimizeResult(Model):
    request_id: str
    summary: str
    structured: dict
    object_events: list              # [{"item","status","location"}]
    report: str
