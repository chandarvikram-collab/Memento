"""Agentic Search logic: query decomposition, a multi-round search loop,
clarifying questions and confidence-aware answers. Works over any MemoryBook."""
import re

from core.memory import (ITEM_SYNONYMS, MemoryBook, RELATIONS, TYPE_WORDS, be, canon_item, hhmm, is_plural,
                         item_label, now, words)
from core.understand import understand

STOP = {"what", "did", "do", "does", "i", "me", "my", "the", "a", "an", "is", "was", "who", "where",
        "when", "to", "about", "say", "said", "tell", "told", "you", "it", "of", "at", "in", "on",
        "today", "earlier", "just", "again", "have", "has", "am", "are", "be", "that", "this",
        "and", "or", "how", "why", "can", "could", "please", "remember", "put", "go", "going"}

SYNONYMS = {
    "pickup": ["picking", "pick", "ride", "drive", "driving", "collect"],
    "picking": ["pickup", "pick", "ride", "drive"],
    "pill": ["pills", "medicine", "meds", "medication", "dose"],
    "ate": ["eat", "lunch", "breakfast", "dinner", "meal"],
    "doctor": ["appointment", "dr"],
    "id": ["card", "license", "id"],
}

HIGH_STAKES = {"pill", "appointment"}
PRONOUNS = {"he", "she", "they", "him", "her", "them"}


def decompose(question: str, llm=None) -> list:
    """Split compound questions into sub-questions."""
    if llm:
        out = llm([{"role": "system", "content":
                    "Split the user's question into the minimal list of simple sub-questions, one per line. "
                    "If it is already simple, return it unchanged. No numbering."},
                   {"role": "user", "content": question}], max_tokens=120)
        if out:
            parts = [p.strip(" -•") for p in out.splitlines() if p.strip()]
            if parts:
                return parts
    parts = re.split(r"\?\s*|\s+and (?=(?:did|who|what|where|when|is|was|have|has)\b)", question, flags=re.I)
    return [p.strip() for p in parts if p and p.strip()]


def _resolve(question: str, identity: dict, steps: list) -> tuple:
    """Turn 'my sister' into a name using long-term identity markers."""
    people = []
    q = question.lower()
    for rel in RELATIONS:
        if re.search(rf"\b{rel}\b", q):
            name = identity.get("people", {}).get(rel)
            if name:
                steps.append(f"Looked up '{rel}' in identity → {name}")
                people.append(name)
    for m in re.finditer(r"\b([A-Z][a-z]+)\b", question):
        if m.group(1).lower() not in STOP and m.start() > 0:
            people.append(m.group(1))
    return people


def _type_hint(question: str) -> str | None:
    q = question.lower()
    if re.search(r"\bwhere\b.*\b(my|the)\b", q):
        return "object"
    for typ, ws in TYPE_WORDS.items():
        if typ != "object" and any(re.search(rf"\b{re.escape(w)}\b", q) for w in ws):
            return typ
    return None


def _score(e: dict, kw: set, people: list, typ: str | None) -> float:
    s = 2 * len(kw & words(e["content"]))
    if people and (e.get("who") in people or any(p.lower() in e["content"].lower() for p in people)):
        s += 3
    if typ and e["type"] == typ:
        s += 2
    s += min(1.0, (e["time"] - (now() - 86400)) / 86400)  # slight recency boost
    return s


def search_one(book: MemoryBook, question: str, steps: list) -> dict:
    people = _resolve(question, book.identity, steps)
    typ = _type_hint(question)
    kw = words(question) - STOP - {p.lower() for p in people}
    rounds = [
        ("people + keywords + type", kw, people, typ),
        ("keywords with synonyms", kw | {s for k in kw for s in SYNONYMS.get(k, [])}, people, typ),
        ("wider: type or person only", set(), people, typ),
    ]
    for label, k, p, t in rounds:
        steps.append(f"Search ({label}): keywords={sorted(k) or '-'} people={p or '-'} type={t or '-'}")
        scored = [(_score(e, k, p, t), e) for e in book.active()]
        scored = [x for x in scored if x[0] >= 2]
        scored.sort(key=lambda x: (round(x[0]), {"low": 0, "medium": 1, "high": 2}[x[1]["confidence"]],
                                   x[1]["time"]), reverse=True)
        if scored:
            steps.append(f"Found {len(scored)} match(es); best: \"{scored[0][1]['content']}\"")
            return {"hits": scored, "people": people, "type": t}
        steps.append("Nothing yet, widening search…")
    return {"hits": [], "people": people, "type": typ}


def _needs_clarification(question: str, hits: list) -> list | None:
    """Ambiguous pronoun + several different people with near-equal scores → ask."""
    if not (words(question) & PRONOUNS) or len(hits) < 2:
        return None
    top = hits[0][0]
    whos = []
    for s, e in hits:
        if top - s <= 1 and e.get("who") and e["who"] not in whos:
            whos.append(e["who"])
    return whos if len(whos) > 1 else None


FLIP = [(r"\bI'm\b", "you're"), (r"\bI am\b", "you are"), (r"\bI\b", "you"), (r"\bme\b", "you"),
        (r"\bmy\b", "your"), (r"\bmine\b", "yours"), (r"\bmyself\b", "yourself")]


def second_person(text: str) -> str:
    for a, b in FLIP:
        text = re.sub(a, b, text, flags=re.I)
    return text[0].upper() + text[1:] if text else text


def _phrase(e: dict) -> str:
    when = hhmm(e["time"])
    src = f" ({e['who']} told you at {when})" if e.get("who") and e["type"] in ("conversation", "appointment") \
        else f" (logged at {when})"
    c = second_person(e["content"]).rstrip(".")
    if e["confidence"] == "low":
        return f"I'm not completely sure, but I have: {c}{src}."
    if e["confidence"] == "medium":
        return f"I think {c[0].lower() + c[1:]}{src}."
    return f"{c}{src}."


# ---------------- multi-hop "where is X" ----------------
WHERE_RE = re.compile(r"\bwhere(?:'s|’s|s| is| are|'re| did i (?:put|leave)| have i (?:put|left))?\s+(?:my|the)\s+"
                      r"([a-z'’ ]+?)\s*(?:\?|$|\s(?:is|are|now|right now)\b)", re.I)
PLACE_STOP = {"in", "on", "at", "under", "inside", "your", "my", "the", "a", "of", "into"}
MAX_HOPS = 3


def _how(place: dict) -> str:
    t = hhmm(place["time"])
    if place.get("long_term"):
        return "you told me"
    if place.get("kind") == "holder" and place["source"] in ("user_confirmed", "user_said"):
        return f"you told me at {t}"
    return {"user_confirmed": f"you put {'them' if is_plural(place.get('name', '')) else 'it'} there at {t}", "user_said": f"you told me at {t}",
            "scene": f"I saw it at {t}"}.get(place["source"], f"logged at {t}")


def _hedge(clause: str, conf: str) -> str:
    if conf == "low":
        return "I'm not completely sure, but " + clause
    if conf == "medium":
        return "I think " + clause
    return clause


def _it(name: str) -> str:
    return "them" if is_plural(name) else "it"


def _clause(c: dict) -> str:
    """One hop as words: 'Bob put your phone on the table at 4:36 PM' / 'your phone is with Bob (...)'."""
    n, t = c["name"], hhmm(c["time"])
    mover = c.get("mover")
    if c["kind"] == "inside":
        return f"your {n} {be(n)} in your {c['container']}"
    if c["kind"] == "holder":
        if mover and mover == c["holder"] and not c.get("location"):
            return f"{mover} took your {n} at {t}"
        where = f", {c['location']}" if c.get("location") else ""
        return f"your {n} {be(n)} with {c['holder']}{where} ({_how(c)})"
    if mover:
        return f"{mover} put your {n} {c['location']} at {t}"
    return f"your {n} {be(n)} {c['location']} ({_how(c)})"


def _before(c: dict, named: bool = False) -> str | None:
    p = c.get("previous")
    if not p:
        return None
    it = _it(c["name"])
    if named:  # several items in the answer: say which one moved
        subj = f"your {c['name']}"
        verb = "were" if is_plural(c["name"]) else "was"
        if p["kind"] == "holder":
            return f"Before that, {p['holder']} had {subj}."
        return f"Before that, {subj} {verb} " + (f"in your {p['container']}." if p["kind"] == "inside"
                                                 else f"{p['location']}.")
    if p["kind"] == "holder":
        return f"Before that, {p['holder']} had {it}."
    if p["kind"] == "inside":
        return f"Before that, {it} {'were' if it == 'them' else 'was'} in your {p['container']}."
    return f"Before that, {it} {'were' if it == 'them' else 'was'} {p['location']}."


def where_answer(book: MemoryBook, steps: list, asked: str, key: str) -> dict:
    """'Where's my license?' -> license = ID -> inside wallet -> wallet in back pocket. Max 3 hops.
    Uses the latest place of each item and mentions the previous one when it changed."""
    asked = re.sub(r"\bid\b", "ID", asked)  # say "ID", not "id"
    syns = [x for x in ITEM_SYNONYMS.get(key, []) if x != asked.lower()][:4]
    steps.append(f"Resolved '{asked}' → {item_label(key)}" + (f" (same as: {', '.join(syns)})" if syns else ""))
    chain, cur, seen = [], key, {key}
    for hop in range(1, MAX_HOPS + 1):
        place = book.where_is(cur)
        name = asked if cur == key else item_label(cur)
        if not place:
            steps.append(f"Hop {hop}: no structured record of where your {name} {be(name)}")
            break
        place = dict(place, item=cur, name=name)
        chain.append(place)
        conf = "" if place["confidence"] == "high" else f", {place['confidence']} confidence"
        if place["kind"] == "inside":
            steps.append(f"Hop {hop}: {name} → inside your {place['container']} ({_how(place)}{conf})")
            if place["container"] in seen:
                steps.append("Loop in containment facts → stopping")
                break
            seen.add(place["container"])
            cur = place["container"]
            if hop == MAX_HOPS:
                steps.append(f"Stopped after {MAX_HOPS} hops")
            continue
        if place["kind"] == "holder":
            steps.append(f"Hop {hop}: {name} → with {place['holder']} ({_how(place)}{conf})")
        elif place["kind"] == "location":
            by = f", moved by {place['mover']}" if place.get("mover") else ""
            steps.append(f"Hop {hop}: {name} → {place['location']} ({_how(place)}{by}{conf})")
        else:
            steps.append(f"Hop {hop}: {name} → went out of view at {hhmm(place['time'])}, place unknown")
        if place.get("previous"):
            pv = place["previous"]
            was = {"holder": f"with {pv.get('holder')}", "inside": f"in your {pv.get('container')}"}.get(
                pv["kind"], pv.get("location"))
            steps.append(f"Latest place wins; before that ({hhmm(pv['time'])}) it was {was}")
        break
    if not chain:
        # no structured record: only accept memories that actually mention this item (never another item's place)
        names = ITEM_SYNONYMS.get(key, [asked.lower(), asked.lower().rstrip("s")])
        hits = [e for e in book.active() if any(re.search(rf"\b{re.escape(n)}\b", e["content"].lower()) for n in names)]
        if hits:
            best = max(hits, key=lambda e: e["time"])
            steps.append(f"Found a note that mentions your {asked}: \"{best['content']}\"")
            return {"answer": _phrase(best), "steps": steps, "confidence": best["confidence"],
                    "needs_clarification": False}
        steps.append(f"No memory mentions your {asked} → not guessing")
        return {"answer": f"I don't have a record of where your {asked} {be(asked)}, so I won't guess.",
                "steps": steps, "confidence": "low", "needs_clarification": False}
    clauses = []
    for i, c in enumerate(chain):
        last = i == len(chain) - 1
        if c["kind"] == "unknown":  # already says it's unknown: no extra hedge
            clauses.append(("but " if clauses else "") +
                           f"your {c['name']} went out of view at {hhmm(c['time'])} and I don't know where "
                           f"{'they are' if is_plural(c['name']) else 'it is'} now")
            continue
        cl = _clause(c)
        if c["kind"] == "inside" and last:  # we know what it's in, but not where that is
            cl += f". I don't have a record of where your {c['container']} is right now"
        clauses.append(("and " if clauses else "") + _hedge(cl, c["confidence"]))
    text = ", ".join(clauses)
    text = text[0].upper() + text[1:] + "."
    before = _before(chain[-1], named=len(chain) > 1)
    if before:
        text += " " + before
    confs = [c["confidence"] for c in chain]
    conf = min(confs, key=lambda x: {"low": 0, "medium": 1, "high": 2}[x])
    steps.append(f"Answer follows {len(chain)} hop(s), confidence {conf}")
    return {"answer": text, "steps": steps, "confidence": conf, "needs_clarification": False}


def _place_words(s: str) -> set:
    return {w for w in re.findall(r"[a-z]+", (s or "").lower()) if w not in PLACE_STOP}


def contents_answer(book: MemoryBook, steps: list, place: str, prep: str = "on") -> dict:
    """Reverse lookup: 'What's on the table?' -> every item whose LATEST place matches (fuzzy), with times."""
    want = _place_words(place)
    keys = list(ITEM_SYNONYMS) + sorted({e["item"] for e in book.active() if e.get("item")} - set(ITEM_SYNONYMS))
    steps.append(f"Reverse lookup: checking the latest place of {len(keys)} items for '{place}'")
    found = []
    for key in keys:
        p = book.where_is(key)
        if not p or p["kind"] == "unknown":
            continue
        where = p.get("location") or (f"in your {p['container']}" if p["kind"] == "inside" else "") or ""
        hit = bool(want) and (want <= _place_words(where) or (p["kind"] == "inside" and p["container"] in want))
        if hit:
            steps.append(f"{item_label(key)} → {where} ✓ (latest, {hhmm(p['time'])})")
            found.append(dict(p, item=key, name=item_label(key)))
    if not found:
        steps.append("No item's latest place matches → not guessing")
        art = "your" if prep == "in" and "pocket" in want else "the"
        return {"answer": f"I don't have anything recorded {prep} {art} {place}.", "steps": steps,
                "confidence": "low", "needs_clarification": False}
    sentences = []
    for c in found:
        s = _hedge(_clause(c), c["confidence"])
        inside = [item_label(k) for k in ITEM_SYNONYMS
                  if k != c["item"] and (w := book.where_is(k)) and w["kind"] == "inside" and w["container"] == c["item"]]
        if inside:
            s += f", with your {' and '.join(inside)} inside"
            steps.append(f"{' and '.join(inside)} → inside your {c['name']} (so also there)")
        sentences.append(s[0].upper() + s[1:] + ".")
    conf = min((c["confidence"] for c in found), key=lambda x: {"low": 0, "medium": 1, "high": 2}[x])
    steps.append(f"Found {len(found)} item(s)")
    return {"answer": " ".join(sentences), "steps": steps, "confidence": conf, "needs_clarification": False}


def answer(book: MemoryBook, question: str, llm=None, ask=None) -> dict:
    """llm: optional free-text LLM (rephrasing); ask: optional strict-JSON parser (question understanding)."""
    steps = []
    q = understand(question, ask)
    kind_word = {"location": "where is it", "contents": "what is there", "conversation": "what was said",
                 "event": "did it happen", "person": "who"}[q["kind"]]
    target = item_label(q["target"]) if q["item"] else q["target"]
    steps.append(f"Understood '{question.strip()}' as: " + (f"{target} ({kind_word})" if target else kind_word)
                 + (" [LLM]" if q["via"] == "llm" else ""))
    if q["kind"] == "contents" and q["target"]:
        return contents_answer(book, steps, q["target"], q.get("prep", "on"))
    if q["kind"] == "location" and q["target"]:
        m = WHERE_RE.search(question.strip())
        said = m.group(1).strip().lower().replace("’", "'") if m else None
        key = q["target"] if q["item"] else canon_item(q["target"])
        asked = said if said and canon_item(said) == key else item_label(key)  # keep the user's word ("license")
        return where_answer(book, steps, asked, key)
    subs = decompose(question, llm)
    if len(subs) > 1:
        steps.append(f"Split question into {len(subs)} parts: {subs}")
    parts, confs, missing = [], [], []
    for sq in subs:
        r = search_one(book, sq, steps)
        if not r["hits"]:
            missing.append(sq)
            continue
        options = _needs_clarification(sq, r["hits"])
        if options:
            steps.append(f"Ambiguous between {options} → asking once")
            return {"answer": f"Do you mean {' or '.join(options)}?", "steps": steps,
                    "confidence": "low", "needs_clarification": True}
        best = r["hits"][0][1]
        if best["type"] in HIGH_STAKES and best["confidence"] == "low":
            steps.append("High-stakes item with low confidence → not confirming")
            parts.append("I'm not sure about that one, so I won't guess. Let's check with your caregiver.")
            confs.append("low")
            continue
        parts.append(_phrase(best))
        confs.append(best["confidence"])
        if best["type"] in HIGH_STAKES and any(e["confidence"] == "low" and e is not best and e["time"] >= best["time"]
                                               and e["type"] == best["type"] for _, e in r["hits"]):
            parts.append("A second one was also logged after that, so please check with your caregiver.")
            steps.append("Found a later low-confidence duplicate → flagging it")
    if missing and not parts:
        return {"answer": "I don't have anything recorded about that. I won't guess. "
                          "Want me to ask your caregiver?",
                "steps": steps, "confidence": "low", "needs_clarification": False}
    if missing:
        parts.append(f"I couldn't find anything about: {'; '.join(missing)}.")
    text = " ".join(parts)
    if llm:  # optional: rephrase gently, strictly grounded in the found text
        better = llm([{"role": "system", "content":
                       "Rewrite this memory answer for someone with short-term memory loss: one or two calm, "
                       "short sentences. Keep every fact, time and name exactly. Keep any uncertainty. "
                       "Add nothing new. Never say 'I already told you'."},
                      {"role": "user", "content": f"Question: {question}\nAnswer: {text}"}], max_tokens=120)
        if better:
            text = better
    conf = min(confs, key=lambda c: {"low": 0, "medium": 1, "high": 2}[c]) if confs else "low"
    return {"answer": text, "steps": steps, "confidence": conf, "needs_clarification": False}
