"""Agentic Search logic: query decomposition, a multi-round search loop,
clarifying questions and confidence-aware answers. Works over any MemoryBook."""
import re

from core.memory import (ITEM_SYNONYMS, MemoryBook, RELATIONS, TYPE_WORDS, be, canon_item, hhmm, is_plural,
                         item_label, now, words)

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
WHERE_RE = re.compile(r"\bwhere(?:'s|’s| is| are|'re| did i (?:put|leave)| have i (?:put|left))\s+(?:my|the)\s+"
                      r"([a-z'’ ]+?)\s*(?:\?|$|\bnow\b|\bright now\b)", re.I)
MAX_HOPS = 3


def _how(place: dict) -> str:
    t = hhmm(place["time"])
    if place.get("long_term"):
        return "you told me"
    return {"user_confirmed": f"you put {'them' if is_plural(place.get('name', '')) else 'it'} there at {t}", "user_said": f"you told me at {t}",
            "scene": f"I saw it at {t}"}.get(place["source"], f"logged at {t}")


def _hedge(clause: str, conf: str) -> str:
    if conf == "low":
        return "I'm not completely sure, but " + clause
    if conf == "medium":
        return "I think " + clause
    return clause


def where_answer(book: MemoryBook, question: str, steps: list) -> dict | None:
    """'Where's my license?' -> license = ID -> inside wallet -> wallet in back pocket. Max 3 hops.
    Returns None when the question isn't a where-question or nothing is known (normal search takes over)."""
    m = WHERE_RE.search(question.strip())
    if not m:
        return None
    asked = m.group(1).strip().lower().replace("’", "'")
    key = canon_item(asked)
    asked = re.sub(r"\bid\b", "ID", asked)  # say "ID", not "id"
    syns = [x for x in ITEM_SYNONYMS.get(key, []) if x != asked][:4]
    steps.append(f"Resolved '{asked}' → {item_label(key)}" + (f" (same as: {', '.join(syns)})" if syns else ""))
    chain, cur, seen = [], key, {key}
    for hop in range(1, MAX_HOPS + 1):
        place = book.where_is(cur)
        name = asked if cur == key else item_label(cur)
        if not place:
            steps.append(f"Hop {hop}: no structured record of where your {name} {'are' if name.endswith('s') else 'is'}")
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
        if place["kind"] == "location":
            steps.append(f"Hop {hop}: {name} → {place['location']} ({_how(place)}{conf})")
        else:
            steps.append(f"Hop {hop}: {name} → went out of view at {hhmm(place['time'])}, place unknown")
        break
    if not chain:
        # no structured record: only accept memories that actually mention this item (never another item's place)
        names = ITEM_SYNONYMS.get(key, [asked, asked.rstrip("s")])
        hits = [e for e in book.active() if any(re.search(rf"\b{re.escape(n)}\b", e["content"].lower()) for n in names)]
        if hits:
            best = max(hits, key=lambda e: e["time"])
            steps.append(f"Found a note that mentions your {asked}: \"{best['content']}\"")
            return {"answer": _phrase(best), "steps": steps, "confidence": best["confidence"],
                    "needs_clarification": False}
        steps.append(f"No memory mentions your {asked} → not guessing")
        return {"answer": f"I don't have a record of where your {asked} {'are' if asked.endswith('s') else 'is'}, "
                          "so I won't guess.", "steps": steps, "confidence": "low", "needs_clarification": False}
    clauses = []
    for i, c in enumerate(chain):
        last = i == len(chain) - 1
        if c["kind"] == "inside":
            cl = f"your {c['name']} {be(c['name'])} in your {c['container']}"
            if last:  # we know what it's in, but not where that is
                cl += f". I don't have a record of where your {c['container']} is right now"
        elif c["kind"] == "location":
            cl = f"your {c['name']} {be(c['name'])} {c['location']} ({_how(c)})"
        else:  # already says it's unknown: no extra hedge
            clauses.append(("but " if clauses else "") +
                           f"your {c['name']} went out of view at {hhmm(c['time'])} and I don't know where {'they are' if is_plural(c['name']) else 'it is'} now")
            continue
        clauses.append(("and " if clauses else "") + _hedge(cl, c["confidence"]))
    text = ", ".join(clauses)
    text = text[0].upper() + text[1:] + "."
    confs = [c["confidence"] for c in chain]
    conf = min(confs, key=lambda x: {"low": 0, "medium": 1, "high": 2}[x])
    steps.append(f"Answer follows {len(chain)} hop(s), confidence {conf}")
    return {"answer": text, "steps": steps, "confidence": conf, "needs_clarification": False}


def answer(book: MemoryBook, question: str, llm=None) -> dict:
    steps = []
    w = where_answer(book, question, steps)
    if w:
        return w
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
        if best["type"] in HIGH_STAKES and any(e["confidence"] == "low" and e["time"] > best["time"]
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
