"""Memory Store logic: logging, long/short-term sorting, corrections,
confidence, uncertainty resolution and search tools. Pure Python, no agent code."""
import re
import time
import uuid
from datetime import datetime

SHORT_TERM_TTL = 24 * 3600
PILL_WINDOW = 4 * 3600
CLARIFY_COOLDOWN = 15 * 60
TIME_RE = r"\b(?:at \d{1,2}(?::\d{2})?(?:\s*[ap]m)?|\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,2}\s*[ap]m)\b"
CONF_RANK = {"low": 0, "medium": 1, "high": 2}

DEFAULT_WATCH = ["id", "wallet", "keys", "phone", "pills", "glasses"]

TYPE_WORDS = {
    "pill": ["pill", "pills", "medicine", "medication", "meds", "dose", "tablet"],
    "meal": ["ate", "eat", "breakfast", "lunch", "dinner", "meal", "snack"],
    "visit": ["visited", "visit", "came over", "stopped by"],
    "call": ["called", "call", "phoned", "texted"],
    "appointment": ["appointment", "doctor", "meeting", "pick up", "picking", "pickup"],
    "object": ["put", "placed", "left", "pocket", "drawer", "counter", "bag"],
}

RELATIONS = ["sister", "brother", "mom", "mother", "dad", "father", "wife", "husband",
             "son", "daughter", "friend", "caregiver", "doctor", "nurse", "neighbor", "partner"]


def now() -> float:
    return time.time()


def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%I:%M %p").lstrip("0")


def words(text: str) -> set:
    return set(re.findall(r"[a-z0-9:']+", text.lower()))


def guess_type(text: str) -> str:
    t = text.lower()
    for typ, ws in TYPE_WORDS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", t) for w in ws):
            return typ
    if re.search(r"\b(said|told|says|mentioned)\b", t):
        return "conversation"
    return "note"


def guess_who(text: str, identity: dict) -> str | None:
    m = re.match(r"\s*([A-Z][a-z]+)\s+(said|told|says|mentioned|called|visited)\b", text)
    if m:
        return m.group(1)
    for rel, name in identity.get("people", {}).items():
        if re.search(rf"\b(my )?{rel}\b", text.lower()) or name.lower() in text.lower():
            return name
    return None


class MemoryBook:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.events: list = data.get("events", [])
        self.identity: dict = data.get("identity", {"name": None, "people": {}, "places": {}, "routines": []})
        self.watch: list = data.get("watch", list(DEFAULT_WATCH))
        self.last_asked: dict = data.get("last_asked", {})

    def to_dict(self) -> dict:
        return {"events": self.events, "identity": self.identity,
                "watch": self.watch, "last_asked": self.last_asked}

    # ---------------- long-term vs short-term ----------------
    def try_identity(self, text: str) -> str | None:
        """Long-term identity markers. Returns a confirmation string if stored."""
        t = text.strip()
        m = re.search(r"\bmy name is ([A-Z][a-z]+)", t, re.I)
        if m:
            self.identity["name"] = m.group(1).capitalize()
            return f"I'll remember your name is {self.identity['name']}."
        m = re.search(rf"\bmy ({'|'.join(RELATIONS)})(?:'s name)? is ([A-Z][a-z]+)", t, re.I)
        if m:
            self.identity["people"][m.group(1).lower()] = m.group(2).capitalize()
            return f"I'll remember your {m.group(1).lower()} is {m.group(2).capitalize()}."
        m = re.search(r"\bi live (?:at|in) (.+)", t, re.I)
        if m:
            self.identity["places"]["home"] = m.group(1).strip(" .")
            return "I'll remember where you live."
        m = re.search(r"\b(every (?:day|morning|night|evening)|each (?:day|morning)) (.+)", t, re.I)
        if m:
            self.identity["routines"].append(t.strip(" ."))
            return "I'll remember that routine."
        m = re.search(r"\bwatch (?:for|my) (.+)", t, re.I)
        if m:
            item = m.group(1).strip(" .").lower()
            if item not in self.watch:
                self.watch.append(item)
            return f"I'll keep an eye on your {item}."
        return None

    # ---------------- logging ----------------
    def add(self, text: str, source="user_said", confidence="high", who=None,
            event_type=None, ts=None) -> dict:
        ts = ts or now()
        ev = {
            "id": "evt_" + uuid.uuid4().hex[:6],
            "time": ts,
            "type": event_type or guess_type(text),
            "who": who or guess_who(text, self.identity),
            "content": text.strip(),
            "term": "short",
            "confidence": confidence,
            "source": source,
            "status": "active",
            "corrects": None,
        }
        self.events.append(ev)
        return ev

    def log(self, text: str, source="user_said", confidence="high", who=None, event_type=None) -> str:
        """Main entry for new info: identity -> long-term, everything else -> short-term."""
        msg = self.try_identity(text)
        if msg:
            return msg
        typ = event_type or guess_type(text)
        if typ == "pill" and re.search(r"\b(took|taken|take)\b", text.lower()):
            recent = [e for e in self.active() if e["type"] == "pill"
                      and now() - e["time"] < PILL_WINDOW and e["confidence"] != "low"]
            if recent:
                last = recent[-1]
                self.add(text, source, "low", who, "pill")
                return (f"Careful: you already logged your pill at {hhmm(last['time'])}. "
                        "I've noted this, but please check with your caregiver before taking another.")
        ev = self.add(text, source, confidence, who, typ)
        return f"Got it. I'll remember that ({hhmm(ev['time'])})."

    # ---------------- corrections ----------------
    def correct(self, text: str, source="user_said", rewrite=None) -> str:
        """Never overwrite: add a new entry that supersedes the old one."""
        target = self._find_target(text)
        if not target:
            return "I couldn't find what that correction is about. Can you say what you'd like to fix?"
        new_content = rewrite(target["content"], text) if rewrite else None
        new_content = new_content or self._rule_rewrite(target["content"], text)
        target["status"] = "superseded"
        ev = self.add(new_content, source, "high", target.get("who"), target["type"])
        ev["corrects"] = target["id"]
        extra = ""
        if target["type"] == "pill":
            extra = " I'll let your caregiver know about this change."
        return f"Updated. Now: \"{new_content}\" (was: \"{target['content']}\").{extra}"

    def _find_target(self, text: str) -> dict | None:
        act = self.active()
        if not act:
            return None
        cw = words(text) - {"actually", "no", "it's", "its", "it", "was", "is", "not", "the", "a", "i"}
        best, score = None, 0
        for e in reversed(act):
            s = len(cw & words(e["content"]))
            if s > score:
                best, score = e, s
        if best:
            return best
        if re.search(TIME_RE, text, re.I):  # time correction -> latest event that mentions a time
            for e in reversed(act):
                if re.search(TIME_RE, e["content"], re.I):
                    return e
        return act[-1]

    @staticmethod
    def _rule_rewrite(old: str, correction: str) -> str:
        new_time = re.search(TIME_RE, correction, re.I)
        if new_time and re.search(TIME_RE, old, re.I):
            nt = new_time.group(0).strip()
            nt = nt[3:] if nt.lower().startswith("at ") else nt
            return re.sub(TIME_RE, lambda m: ("at " if m.group(0).lower().startswith("at ") else "") + nt,
                          old, count=1, flags=re.I)
        m = re.search(r"not (\w+),? (?:it was |it's |but )?(\w+)", correction, re.I)
        if m and m.group(1).lower() in old.lower():
            return re.sub(m.group(1), m.group(2), old, flags=re.I)
        return f"{old} (corrected: {correction.strip()})"

    # ---------------- uncertainty resolution ----------------
    def object_event(self, item: str, status: str, location: str | None) -> str | None:
        """Called with Data Minimizer output. Returns a clarification question or None."""
        item_l = item.lower()
        if location:
            self.add(f"Your {item} is {location}.", "scene", "medium", None, "object")
            return None
        if status in ("left_view", "put_away") and any(w in item_l for w in self.watch):
            self.add(f"Your {item} went out of view; location unknown.", "scene", "low", None, "object")
            last = self.last_asked.get(item_l, 0)
            if now() - last > CLARIFY_COOLDOWN:
                self.last_asked[item_l] = now()
                return f"Quick check: where did you just put your {item}?"
        return None

    def confirm(self, item: str, answer: str) -> str:
        loc = answer.strip(" .")
        loc = re.sub(r"^(i (?:just )?(?:put|placed|left) (?:it|them) |it's |its |it is )", "", loc, flags=re.I)
        loc = re.sub(r"\bmy\b", "your", loc, flags=re.I)
        if not re.match(r"^(in|on|at|under|inside|by|next|behind)\b", loc, re.I):
            loc = ("in " if loc.lower().startswith(("your ", "the ")) else "in your ") + loc
        for e in self.active():
            if e["type"] == "object" and item.lower() in e["content"].lower() and e["confidence"] == "low":
                e["status"] = "superseded"
        self.add(f"Your {item} is {loc}.", "user_confirmed", "high", None, "object")
        return f"Got it. Your {item} is {loc}."

    # ---------------- search tools ----------------
    def active(self) -> list:
        cutoff = now() - SHORT_TERM_TTL
        return [e for e in self.events if e["status"] == "active" and e["time"] >= cutoff]

    def search_by_time(self, start: float, end: float) -> list:
        return [e for e in self.active() if start <= e["time"] <= end]

    def search_by_person(self, name: str) -> list:
        n = name.lower()
        return [e for e in self.active() if (e.get("who") or "").lower() == n or n in e["content"].lower()]

    def search_by_keyword(self, text: str) -> list:
        kw = words(text)
        return [e for e in self.active() if kw & words(e["content"])]

    def search_by_type(self, typ: str) -> list:
        return [e for e in self.active() if e["type"] == typ]

    def get_identity(self, field: str | None = None):
        return self.identity.get(field) if field else self.identity

    def daily_summary(self) -> str:
        evs = self.active()
        if not evs:
            return "Nothing logged today yet."
        lines = [f"- {hhmm(e['time'])}: {e['content']}"
                 + ("" if e["confidence"] == "high" else f" ({e['confidence']} confidence)") for e in evs]
        return "Today so far:\n" + "\n".join(lines)
