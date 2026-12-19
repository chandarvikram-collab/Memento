"""Memory Store logic: logging, long/short-term sorting, corrections,
confidence, uncertainty resolution and search tools. Pure Python, no agent code."""
import os
import re
import time
import uuid
from datetime import datetime

SHORT_TERM_TTL = 24 * 3600
PILL_WINDOW = 4 * 3600
CLARIFY_COOLDOWN = 15 * 60  # default; CLARIFY_COOLDOWN_SECONDS in .env overrides it (0 for the live demo)


def clarify_cooldown() -> float:
    """Per-item wait before asking about the same item again. Read at call time (after .env is loaded)."""
    try:
        return float(os.getenv("CLARIFY_COOLDOWN_SECONDS", CLARIFY_COOLDOWN))
    except ValueError:
        return CLARIFY_COOLDOWN
TIME_RE = r"\b(?:at \d{1,2}(?::\d{2})?(?:\s*[ap]m)?|\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,2}\s*[ap]m)\b"
CONF_RANK = {"low": 0, "medium": 1, "high": 2}

DEFAULT_WATCH = ["id", "wallet", "keys", "phone", "pills", "glasses"]

# One canonical name per item, so "license", "driver's license" and "ID card" are the same thing.
ITEM_SYNONYMS = {
    "id": ["id", "id card", "license", "licence", "driver's license", "drivers license", "driver license",
           "driving licence", "driving license", "card", "identity card", "badge"],
    "wallet": ["wallet", "purse", "billfold"],
    "keys": ["keys", "key", "car keys", "house keys", "keychain"],
    "phone": ["phone", "cell phone", "cellphone", "mobile", "iphone", "smartphone"],
    "pills": ["pills", "pill", "pill bottle", "medicine", "meds", "medication", "pillbox"],
    "glasses": ["glasses", "reading glasses", "spectacles", "sunglasses"],
}
_CANON = {syn: canon for canon, syns in ITEM_SYNONYMS.items() for syn in syns}
# portable things another item can be inside of (pockets, tables and drawers are locations, not containers)
CONTAINERS = {"wallet": "wallet", "purse": "wallet", "bag": "bag", "handbag": "bag", "backpack": "backpack",
              "glasses case": "glasses case", "pill box": "pillbox", "pillbox": "pillbox"}


def canon_item(name: str | None) -> str | None:
    """'my Driver's License' -> 'id'. Unknown names are returned cleaned (so 'umbrella' still works)."""
    if not name:
        return None
    n = re.sub(r"^(my|the|a|your)\s+", "", name.strip().lower().strip(" .?!")).replace("’", "'")
    return _CANON.get(n) or _CANON.get(n.rstrip("s")) or n


def be(name: str) -> str:
    """keys/pills/glasses are plural: "your keys are", not "your keys is"."""
    return "are" if is_plural(name) else "is"


def was(name: str) -> str:
    return "were" if is_plural(name) else "was"


def is_plural(name: str) -> bool:
    n = (name or "").lower().strip()
    return n in ("keys", "pills", "glasses", "meds", "sunglasses", "spectacles") or (n.endswith("s") and not n.endswith("ss") and n not in ("id", "glass"))


def item_label(key: str) -> str:
    return "ID" if key == "id" else key


def container_of(location: str | None) -> str | None:
    """'in your wallet' -> 'wallet'; 'in your back pocket' -> None (that's a place, not a container)."""
    if not location:
        return None
    m = re.match(r"^\s*(?:back\s+)?(?:in|into|inside)\s+(?:your|my|the|his|her|their|a)?\s*(.+?)\s*$",
                 location.strip(" ."), re.I)
    return CONTAINERS.get(m.group(1).lower()) if m else None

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
        self.identity.setdefault("containment", {})  # long-term "X is inside Y" facts the user told us
        self.ask = None  # optional strict-JSON LLM parser (shared.config.parse_json); rules are the fallback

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
        m = re.search(r"\bmy ([a-z' ]{2,30}?) (?:is|are|stays|goes|lives) (?:always |usually |kept )?"
                      r"(?:in|inside) (?:my|the) ([a-z ]{2,20}?)\s*[.!]?$", t, re.I)
        if m and container_of("in " + m.group(2)):
            item, cont = canon_item(m.group(1)), container_of("in " + m.group(2))
            self.identity["containment"][item] = {"container": cont, "time": now(), "source": "user_said",
                                                  "confidence": "high", "said": m.group(1).strip().lower()}
            return f"I'll remember your {m.group(1).strip().lower()} is kept in your {m.group(2).strip().lower()}."
        m = re.search(r"\bwatch (?:for|my) (.+)", t, re.I)
        if m:
            item = m.group(1).strip(" .").lower()
            if item not in self.watch:
                self.watch.append(item)
            return f"I'll keep an eye on your {item}."
        return None

    # ---------------- logging ----------------
    def add(self, text: str, source="user_said", confidence="high", who=None,
            event_type=None, ts=None, **fields) -> dict:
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
        ev.update({k: v for k, v in fields.items() if v is not None})  # e.g. item, location, container
        self.events.append(ev)
        return ev

    def log(self, text: str, source="user_said", confidence="high", who=None, event_type=None) -> str:
        """Main entry for new info: identity -> long-term, everything else -> short-term."""
        msg = self.try_identity(text)
        if msg:
            return msg
        if source != "scene":
            from core.understand import parse_move
            mv = parse_move(text, self.identity, self.ask)
            if mv:
                return self.move(text, mv, source)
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

    # ---------------- object locations (each new place supersedes the old one; history is kept) ----------------
    def _place(self, key: str, text: str, source: str, confidence: str, who=None, **fields) -> dict:
        old = [e for e in self.active() if e["type"] == "object" and e.get("item") == key]
        for e in old:
            e["status"] = "superseded"
        ev = self.add(text, source, confidence, who, "object", item=key, **fields)
        if old:
            ev["corrects"] = max(old, key=lambda e: e["time"])["id"]
        return ev

    def move(self, text: str, mv: dict, source="user_said") -> str:
        """A logged message moved an item: 'Bob put my phone on the table', 'Aisha took my wallet'."""
        key, who, holder, loc = mv["item"], mv.get("who"), mv.get("holder"), mv.get("location")
        label = item_label(key)
        cont = container_of(loc)
        if holder and not loc:
            content = (f"{who} took your {label}." if who and who == holder else f"Your {label} {be(label)} with {holder}.")
        elif cont:
            content = f"{(who + ' put') if who else 'You put'} your {label} in your {cont}."
        else:
            content = f"{(who + ' put') if who else 'You put'} your {label} {loc}."
        fields = {"container": cont} if cont else {"location": loc, "holder": holder}
        self._place(key, content, source, "high", who or holder, mover=who, **fields)
        return "Got it. " + content

    # ---------------- uncertainty resolution ----------------
    def contain(self, item: str, container: str, relation="in", source="scene", confidence="medium") -> str:
        """Short-term 'X is inside Y' (or 'X was taken out of Y') seen by the camera or confirmed."""
        key, label = canon_item(item), item_label(canon_item(item))
        if relation == "in":
            self._place(key, f"Your {label} {be(label)} in your {container}.", source, confidence,
                        container=container)
            return f"Got it. Your {label} {be(label)} in your {container}."
        self._place(key, f"Your {label} {was(label)} taken out of your {container}.", source, confidence,
                    container=container, relation="out")
        return f"Noted: your {label} is out of your {container}."

    def object_event(self, item: str, status: str, location: str | None) -> str | None:
        """Called with Data Minimizer output. Returns a clarification question or None."""
        key = canon_item(item)
        label = item_label(key)
        if status in ("inside", "taken_out") and location:
            self.contain(key, container_of("in " + location) or location, "in" if status == "inside" else "out")
            return None
        if location:
            cont = container_of(location)
            if cont:
                self.contain(key, cont)
                return None
            self._place(key, f"Your {label} {be(label)} {location}.", "scene", "medium", location=location)
            return None
        if status in ("left_view", "put_away") and key in {canon_item(w) for w in self.watch}:
            self._place(key, f"Your {label} went out of view; location unknown.", "scene", "low", unknown=True)
            last = self.last_asked.get(key, 0)  # per item: asking about the phone doesn't delay the wallet
            if now() - last >= clarify_cooldown():
                self.last_asked[key] = now()
                return f"Quick check: where did you just put your {label}?"
        return None

    def confirm(self, item: str, answer: str) -> str:
        """The user's answer to 'where did you just put your X?'. Parsed into a holder and/or a place
        ("My friend bob has it" -> with Bob); the raw sentence is never stored as the location."""
        from core.understand import parse_place
        key = canon_item(item)
        label = item_label(key)
        p = parse_place(answer, label, self.identity, self.ask)
        holder, loc = p["holder"], p["location"]
        cont = container_of(loc)
        if holder:
            text = f"Your {label} {be(label)} with {holder}" + (f", {loc}" if loc else "") + "."
            self._place(key, text, "user_confirmed", "high", holder, holder=holder, location=loc)
            return "Got it. " + text
        if cont:
            self._place(key, f"Your {label} {be(label)} in your {cont}.", "user_confirmed", "high", container=cont)
            return f"Got it. Your {label} {be(label)} in your {cont}."
        if not loc:
            return f"Sorry, I didn't catch where your {label} {be(label)}. Could you say it again?"
        self._place(key, f"Your {label} {be(label)} {loc}.", "user_confirmed", "high", location=loc)
        return f"Got it. Your {label} {be(label)} {loc}."

    @staticmethod
    def _cand(e: dict) -> dict | None:
        base = {"time": e["time"], "source": e["source"], "confidence": e["confidence"], "id": e["id"],
                "mover": e.get("mover")}
        if e.get("container"):
            return dict(base, kind="out" if e.get("relation") == "out" else "inside", container=e["container"])
        if e.get("holder"):
            return dict(base, kind="holder", holder=e["holder"], location=e.get("location"))
        if e.get("location"):
            return dict(base, kind="location", location=e["location"])
        if e.get("unknown"):
            return dict(base, kind="unknown", confidence="low")
        return None

    def previous(self, cand: dict) -> dict | None:
        """The place an item was at before its current one (skips 'went out of view' entries)."""
        by_id = {e["id"]: e for e in self.events}
        e = by_id.get(cand.get("id"))
        for _ in range(10):
            e = by_id.get(e.get("corrects")) if e else None
            if not e:
                return None
            c = self._cand(e)
            if c and c["kind"] not in ("unknown", "out"):
                same = all(c.get(f) == cand.get(f) for f in ("kind", "container", "holder", "location"))
                return None if same else c  # only mention the old place if it actually changed
        return None

    def where_is(self, key: str) -> dict | None:
        """Latest known place of an item: a location, a person holding it, a containment fact, or 'out of view'.
        Returns {"kind": "location"|"holder"|"inside"|"unknown", ..., "previous": {...} or None}
        (newest wins; long-term containment is the fallback)."""
        cands = [c for e in self.active() if e.get("item") == key and (c := self._cand(e))]
        best = max(cands, key=lambda c: c["time"]) if cands else None
        lt = self.identity.get("containment", {}).get(key)
        if lt and (best is None or best["kind"] == "unknown" or
                   (best["kind"] == "out" and best["time"] < lt["time"])):
            return {"kind": "inside", "container": lt["container"], "time": lt["time"], "source": "user_said",
                    "confidence": "high", "long_term": True, "previous": None}
        if best and best["kind"] == "out":
            return None
        if best and lt and best["kind"] == "inside" and best["container"] == lt["container"]:
            best = dict(best, confidence="high")  # camera and the user agree
        if best:
            best = dict(best, previous=self.previous(best))
        return best

    # ---------------- search tools ----------------
    def active(self) -> list:
        cutoff = now() - SHORT_TERM_TTL
        return [e for e in self.events if e["status"] == "active" and e["time"] >= cutoff]

    def recent(self) -> list:
        """Everything from the short-term window, superseded entries included (readers filter with active();
        the history lets Agentic Search say where an item was before it moved)."""
        cutoff = now() - SHORT_TERM_TTL
        return [e for e in self.events if e["time"] >= cutoff]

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
