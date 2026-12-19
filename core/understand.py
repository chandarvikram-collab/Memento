"""Natural-language understanding for Memento: three small parsers.

Each one asks the LLM for strict JSON when `ask` is given (shared.config.parse_json: temperature 0,
short timeout) and falls back to rule-based parsing when there is no key, the call fails, or the JSON is
not usable. Pure functions: no agent code, testable offline (ask=None)."""
import re

from core.memory import ITEM_SYNONYMS, RELATIONS, canon_item, item_label

ITEMS = list(ITEM_SYNONYMS)  # canonical: id, wallet, keys, phone, pills, glasses
_SYN_RE = "|".join(sorted({re.escape(s) for syns in ITEM_SYNONYMS.values() for s in syns} | {"cards"},
                          key=len, reverse=True))
PREP = r"(?:on|in|into|inside|under|underneath|next to|beside|by|behind|at|near)"
SELF = {"i", "me", "myself", "you", "yourself", "user", "the user"}
KINDS = {"location", "contents", "conversation", "event", "person"}


def _people(identity: dict) -> str:
    p = (identity or {}).get("people", {})
    return ", ".join(f"{rel}: {name}" for rel, name in p.items()) or "none known"


def person(raw, identity: dict) -> str | None:
    """'my friend bob' -> 'Bob'; 'my sister' -> 'Aisha' (from identity); 'me' -> None."""
    if not raw or not isinstance(raw, str):
        return None
    t = re.sub(r"^(?:to\s+)?(?:my|your|the|a)\s+", "", raw.strip(" .,!?").lower())
    if not t or t in SELF or t in ("null", "none", "unknown", "someone"):
        return None
    people = (identity or {}).get("people", {})
    parts = t.split()
    if parts[0] in RELATIONS:
        if len(parts) > 1:              # "friend bob" -> Bob
            return " ".join(parts[1:3]).title()
        return people.get(parts[0]) or f"your {parts[0]}"   # "sister" -> Aisha
    for rel, name in people.items():
        if t == name.lower():
            return name
    return " ".join(parts[:2]).title()


def place(raw) -> str | None:
    """'back pocket' -> 'in your back pocket'; 'on the table' stays; 'my car' -> 'in your car'."""
    if not raw or not isinstance(raw, str):
        return None
    loc = raw.strip(" .,!?")
    loc = re.sub(r"^(?:i (?:just )?(?:put|placed|left) (?:it|them) |it's |its |it is |they're |they are |"
                 r"it was |they were )", "", loc, flags=re.I)
    if not loc or loc.lower() in ("null", "none", "unknown"):
        return None
    loc = re.sub(r"\bmy\b", "your", loc, flags=re.I)
    loc = re.sub(r"^into\b", "in", loc, flags=re.I)
    loc = re.sub(rf"^{PREP}\b", lambda m: m.group(0).lower(), loc, flags=re.I)  # "In my pocket" -> "in your pocket"
    if not re.match(rf"^{PREP}\b", loc, re.I):
        loc = ("in " if re.match(r"^(your|the|a)\b", loc, re.I) else "in your ") + loc
    return loc[:80]


# ---------------- 1. clarify answer -> holder / location ----------------
PLACE_SYSTEM = (
    "A memory aid asked the user where one of their items is. Extract who has it and/or where it is. "
    'Reply with ONLY JSON: {"holder": <name or relation of the person who has it now, e.g. "Bob" or "sister", '
    'or null>, "location": <short place phrase from the user\'s point of view, e.g. "back pocket", '
    '"on the kitchen table", or null>}. Use only what the user said. If the user has it on them, use a location.')

_REL = "|".join(RELATIONS)
_HOLDER_RULES = [
    rf"\b(?:gave|handed|lent|passed|left)\s+(?:it|them)\s+(?:to|with)\s+(?P<p>(?:my\s+)?(?:(?:{_REL})\s+)?[a-z]+)",
    rf"^(?P<p>(?:my\s+)?(?:(?:{_REL})\s+)?[a-z]+)\s+(?:has|have|took|grabbed|borrowed|is holding|kept)\s+(?:it|them)\b",
    rf"^(?:it'?s|its|they'?re|it is|they are)?\s*with\s+(?P<p>(?:my\s+)?(?:(?:{_REL})\s+)?[a-z]+)\s*[.!]?$",
]


def parse_place(answer: str, item: str, identity: dict, ask=None) -> dict:
    """User's reply to 'where did you just put your X?' -> {"holder", "location", "via"}."""
    if ask:
        d = ask(PLACE_SYSTEM, f"Item: {item}\nKnown people: {_people(identity)}\nUser's answer: {answer}")
        if d and (d.get("holder") or d.get("location")):
            h, loc = person(d.get("holder"), identity), place(d.get("location"))
            if h or loc:
                return {"holder": h, "location": None if h and not d.get("location") else loc, "via": "llm"}
    t = answer.strip()
    for rule in _HOLDER_RULES:
        m = re.search(rule, t, re.I)
        if m and person(m.group("p"), identity):
            return {"holder": person(m.group("p"), identity), "location": None, "via": "rules"}
    return {"holder": None, "location": place(t), "via": "rules"}


# ---------------- 2. free-text log that moves an item ----------------
MOVE_SYSTEM = (
    "Does this message say that one of the user's personal items was put somewhere, moved, taken, or given to "
    "someone? Items: id (ID card, driver's license), wallet, keys, phone, pills, glasses. "
    'Reply with ONLY JSON: {"item": "id|wallet|keys|phone|pills|glasses" or null, "location": <new place phrase, '
    'e.g. "on the table", "in the car", or null>, "holder": <person who has it now, or null>, "who": <person who '
    'moved it, e.g. "Aisha" in "Aisha took my wallet": a name or relation, "I" if the user did it, or null>}. If no item is moved, "item" is null. '
    "Saying where something is kept in general (\"my license is in my wallet\") is not a move: item null.")

_WHO = rf"(?P<who>i|(?:my\s+(?:{_REL})(?:\s+[a-z]+)?)|[A-Z][a-z]+)"
_MOVE_RULES = [  # (regex, kind)
    (rf"^{_WHO}\s+(?:just\s+)?(?:put|placed|left|set|dropped|hid|moved|stuck|threw|tossed)\s+(?:my|your|the)\s+"
     rf"(?P<item>{_SYN_RE})\s+(?P<loc>{PREP}\b.+?)\s*[.!]?$", "place"),
    (rf"^{_WHO}\s+(?:just\s+)?(?:took|grabbed|borrowed|has|have|picked up)\s+(?:my|your|the)\s+(?P<item>{_SYN_RE})\b"
     rf"(?:\s+(?P<loc>{PREP}\b.+?))?\s*[.!]?$", "take"),
    (rf"^{_WHO}\s+(?:just\s+)?(?:gave|handed|lent|passed)\s+(?:my|your|the)\s+(?P<item>{_SYN_RE})\s+to\s+"
     rf"(?P<holder>.+?)\s*[.!]?$", "give"),
    (rf"^{_WHO}\s+(?:just\s+)?(?:gave|handed|lent|passed)\s+(?P<holder>(?:my\s+)?[a-z]+(?:\s+[a-z]+)?)\s+(?:my|your|the)\s+"
     rf"(?P<item>{_SYN_RE})\s*[.!]?$", "give"),
]


def mentions_item(text: str) -> bool:
    return bool(re.search(rf"\b(?:{_SYN_RE})\b", text, re.I))


def _item(raw) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    r = raw.strip().lower()
    if r == "cards":
        return "wallet"
    k = canon_item(r)
    return k if k in ITEMS else None


def parse_move(text: str, identity: dict, ask=None) -> dict | None:
    """'Bob put my phone on the table' -> {"item": "phone", "location": "on the table", "holder": None,
    "who": "Bob", "via"}. None when the message doesn't move a watch-list item."""
    t = text.strip()
    if t.endswith("?") or not mentions_item(t):
        return None
    if ask:
        d = ask(MOVE_SYSTEM, f"Known people: {_people(identity)}\nMessage: {t}")
        if d is not None:  # the model answered: trust a clear "no move" too
            item = _item(d.get("item"))
            if not item:
                return None
            who, holder, loc = person(d.get("who"), identity), person(d.get("holder"), identity), place(d.get("location"))
            if holder and not who and re.match(rf"^\s*(?:my\s+\w+\s+)?{re.escape(holder)}\b", t, re.I):
                who = holder  # "Aisha took my wallet": Aisha moved it
            if loc or holder:
                return {"item": item, "location": loc, "holder": holder, "who": who, "via": "llm"}
    for rule, kind in _MOVE_RULES:
        m = re.search(rule, t, re.I)
        if not m:
            continue
        item = _item(m.group("item"))
        if not item:
            continue
        who = person(m.group("who"), identity)
        loc = place(m.groupdict().get("loc"))
        holder = person(m.group("holder"), identity) if kind == "give" else (who if kind == "take" and not loc else None)
        if loc or holder:
            return {"item": item, "location": loc, "holder": holder, "who": who, "via": "rules"}
    return None


# ---------------- 3. question understanding ----------------
QUERY_SYSTEM = (
    "Rewrite the user's question to a personal memory aid into a search target. "
    'Reply with ONLY JSON: {"target": <what is asked about: if it refers to one of the user\'s items, use exactly '
    "one of id, wallet, keys, phone, pills, glasses (resolve descriptions and synonyms: 'the thing I attend calls "
    "with' -> phone, 'my cards' -> wallet, 'my license' / 'driver's license' -> id, 'my meds' -> pills); otherwise "
    'a short topic or person, or null; for "contents" the place asked about, e.g. "table", "pocket">, '
    '"kind": "location" (where an item is) | "contents" (what is at / in a place: "what\'s on the table?", '
    '"what do I have in my pocket?") | "conversation" (what someone said) | "event" (whether/when something '
    'happened) | "person" (who someone is, or who is doing something)}')

WHERE_ANY = re.compile(r"\bwhere(?:'s|’s|s| is| are|'re| did i (?:put|leave)| have i (?:put|left))?\s+(?:my|the)\s+"
                       r"(.+?)\s*(?:\?|$|\s(?:is|are|now|right now)\b)", re.I)
CONTENTS = re.compile(r"^\s*(?:what(?:'s|’s|s| is| are)?|what do i have|what have i got|what did i (?:put|leave)|"
                      r"what(?:'s|s| is)? there)\s+(?:(?:left|kept|sitting|lying)\s+)?"
                      r"(?P<prep>on|in|inside|under|at)\s+(?:the|my|your)\s+(?P<place>[a-z ]+?)\s*[?.!]*$", re.I)
DESCRIPTIONS = [  # rule fallback for descriptions instead of names
    (r"\b(?:calls?|call people|ring|text(?:ing)?|phone)\b", "phone"),
    (r"\bcards\b|\bmoney\b|\bcash\b", "wallet"),
    (r"\b(?:see|read)\b", "glasses"),
    (r"\b(?:medicine|meds|medication|tablets)\b", "pills"),
    (r"\b(?:unlock|lock|open the door|start the car|front door)\b", "keys"),
    (r"\b(?:license|licence|identification)\b", "id"),
]


def _rule_query(q: str) -> dict:
    ql = q.lower().replace("’", "'")
    c = CONTENTS.match(ql)
    if c:
        return {"target": c.group("place").strip(), "kind": "contents", "item": False, "prep": c.group("prep")}
    m = WHERE_ANY.search(ql)
    if m or re.search(r"\bwhere\b", ql):
        phrase = (m.group(1) if m else ql).strip()
        key = _item(phrase)
        if not key:
            if re.search(r"\b(?:thing|one|stuff|device|object)\b", phrase) or not m:
                key = next((k for rx, k in DESCRIPTIONS if re.search(rx, phrase)), None)
        return {"target": key or (phrase if m else None), "kind": "location", "item": bool(key)}
    if re.search(r"\b(?:said|say|says|tell|told|mention)\b", ql):
        return {"target": None, "kind": "conversation", "item": False}
    if re.search(r"^\s*who\b", ql):
        return {"target": None, "kind": "person", "item": False}
    return {"target": None, "kind": "event", "item": False}


def understand(question: str, ask=None) -> dict:
    """-> {"target", "kind", "item": bool (target is a canonical watch item), "via"}."""
    if ask:
        d = ask(QUERY_SYSTEM, question)
        if d and str(d.get("kind", "")).lower() in KINDS:
            kind = str(d["kind"]).lower()
            if kind == "contents" or CONTENTS.match(question.lower().replace("’", "'")):
                r = _rule_query(question)  # the rules give the clean place word ("table")
                if r["kind"] == "contents":
                    return dict(r, via="llm")
                place_word = re.sub(r"^(?:on|in|inside|under|at)?\s*(?:the|my|your)?\s*", "",
                                    str(d.get("target") or "").lower()).strip()
                if place_word and place_word not in ("null", "none"):
                    return {"target": place_word, "kind": "contents", "item": False, "prep": "in", "via": "llm"}
            raw = str(d.get("target") or "").strip().lower()
            raw = "" if raw in ("null", "none", "unknown", "n/a") else raw
            key = _item(raw)
            target = key or (raw[:40] or None)
            if kind == "location" and not key:  # the model may miss an item (or a name) the rules know
                r = _rule_query(question)
                if r["item"] or (r["target"] and not target):
                    return dict(r, via="rules")
            return {"target": target, "kind": kind, "item": bool(key), "via": "llm"}
    return dict(_rule_query(question), via="rules")


def target_label(key: str) -> str:
    return item_label(key)
