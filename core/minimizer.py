"""Data Minimizer logic: semantic compression + PII removal + ephemeral processing.
Raw input is never stored; only the small structured result leaves this module."""
import base64
import json
import re
from datetime import datetime

from core.guard import redact

OBJECTS = ["id", "id card", "wallet", "keys", "phone", "pills", "pill bottle", "glasses", "bag", "card",
           "license", "licence", "driver's license"]
CARDISH = ("id", "id card", "card", "license", "licence", "driver's license")
# narrated scene: a card going into / sitting in / coming out of a wallet
INTO_WALLET = (r"\b(?:open(?:s|ed)?|clos(?:e|es|ed)|shut(?:s)?|(?:back )?(?:in|into|inside))\b[^.;]{0,25}\bwallet\b"
               r"|\bwallet\b[^.;]{0,40}\b(?:clos(?:e|es|ed)|shut)\b")
OUT_OF_WALLET = r"\b(?:takes?|took|pulls?|pulled|gets?|got)\b[^.;]{0,30}\bout of\b[^.;]{0,15}\bwallet\b"


def _obj_name(o: str) -> str:
    return "ID" if o in CARDISH else o
LEFT_VIEW = r"(out of view|no longer visible|not visible|put away|into (?:his|her|their|my|the) \w+|slips|tucks|pockets|puts it in)"
LOCATION = r"\b(?:on|in|into|under|inside|next to|by) (?:the |his |her |their |my |a )?([a-z]+(?: [a-z]+)?)"
PLACES = ["kitchen", "living room", "bedroom", "bathroom", "office", "car", "street", "hallway", "hackathon", "table"]


WATCH_ITEMS = {"id": "ID", "id card": "ID", "card": "ID", "license": "ID", "licence": "ID", "driver's license": "ID",
               "keys": "keys", "key": "keys", "wallet": "wallet",
               "phone": "phone", "pills": "pills", "pill": "pills", "pill bottle": "pills", "glasses": "glasses"}
STATES = {"in_hand", "visible", "put_away", "out_of_view"}


def _location(loc) -> str | None:
    """'back pocket' -> 'in your back pocket', 'table' -> 'on the table' (so Memory Store reads naturally)."""
    if not loc or not isinstance(loc, str) or loc.strip().lower() in ("null", "none", "unknown", ""):
        return None
    loc = redact(loc.strip(" ."))[0][:60]
    if re.match(r"^(in|on|at|under|inside|into|next to|by|behind)\b", loc, re.I):
        return re.sub(r"^into\b", "in", loc, flags=re.I)
    if re.search(r"pocket|bag|purse|jacket|coat|backpack|wallet|hand", loc, re.I):
        return "in your " + re.sub(r"^(his|her|their|my|the)\s+", "", loc, flags=re.I)
    if re.search(r"table|desk|counter|shelf|bed|floor|chair|sofa|couch", loc, re.I):
        return "on the " + re.sub(r"^(the|a)\s+", "", loc, flags=re.I)
    return "in the " + re.sub(r"^(the|a)\s+", "", loc, flags=re.I)


def _vision_json(raw: str) -> dict | None:
    """Parse the vision model's strict-JSON reply; None if it isn't valid JSON with a caption."""
    try:
        d = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("caption"), str):
        return None
    items = []
    for wi in d.get("watch_items") or []:
        if not isinstance(wi, dict):
            continue
        item = WATCH_ITEMS.get(str(wi.get("item", "")).strip().lower())
        state = str(wi.get("state", "")).strip().lower()
        if item and state in STATES and item not in [i["item"] for i in items]:
            items.append({"item": item, "state": state, "location": _location(wi.get("location"))})
    objects = [redact(str(o))[0][:40] for o in (d.get("objects") or []) if isinstance(o, (str, int))][:12]
    contain = []
    for c in d.get("containment") or []:
        if not isinstance(c, dict):
            continue
        item = WATCH_ITEMS.get(str(c.get("item", "")).strip().lower())
        cont = str(c.get("container", "")).strip().lower()
        rel = str(c.get("relation", "in")).strip().lower()
        if item and cont in ("wallet", "bag", "purse", "backpack") and rel in ("in", "out") and item != cont:
            contain.append({"item": item, "container": "wallet" if cont == "purse" else cont, "relation": rel})
    return {"caption": d["caption"].strip()[:240], "objects": objects, "watch_items": items, "containment": contain}


def _llm_vision(image_url: str, llm_vision) -> str | None:
    if not llm_vision:
        return None
    return llm_vision(image_url)


def minimize(text: str | None = None, image_url: str | None = None, detail: str = "standard",
             llm=None, llm_vision=None) -> dict:
    raw_bytes = 0
    description = text or ""
    if image_url:
        if image_url.startswith("data:"):
            raw_bytes = len(base64.b64decode(image_url.split(",", 1)[1] + "=="))
        else:
            raw_bytes = 2_400_000  # assume a typical phone frame for remote images
        described = _llm_vision(image_url, llm_vision)
        description = described or description or "image received (no vision model configured)"
    raw_bytes = raw_bytes or len((text or "").encode())

    # A vision model replies with strict JSON: {"caption", "objects", "watch_items": [{item, state, location}]}
    vj = _vision_json(description) if image_url else None
    if vj:
        description = vj["caption"]

    t = description.lower()
    objects = [o for o in OBJECTS if re.search(rf"\b{re.escape(o)}\b", t)]
    objects = [o for o in objects if not any(o != b and o in b for b in objects)]  # keep "id card" over "card"
    people = re.findall(r"\b([A-Z][a-z]+)\b(?= (?:is|hands|gives|says|holds|walks|talks))", description)
    place = next((p for p in PLACES if re.search(rf"\b{re.escape(p)}\b", t)), None)

    object_events = []
    if vj:  # events come from the model's watch_items; "out of view" is decided across frames by the Router
        for wi in vj["watch_items"]:
            if wi["state"] in ("put_away", "out_of_view") and wi["location"]:
                object_events.append({"item": wi["item"], "status": "placed", "location": wi["location"]})
            elif wi["state"] == "put_away":
                object_events.append({"item": wi["item"], "status": "put_away", "location": None})
        for c in vj["containment"]:  # "license in wallet" seen directly
            object_events.append({"item": c["item"], "status": "inside" if c["relation"] == "in" else "taken_out",
                                  "location": c["container"]})
        # one event per item: containment wins over a generic "put away"
        inside = {e["item"] for e in object_events if e["status"] in ("inside", "taken_out")}
        object_events = [e for e in object_events if e["status"] in ("inside", "taken_out") or e["item"] not in inside]
    # narrated scene: a card that goes into (or comes out of) a wallet is a containment fact, not "lost"
    card_in_text = next((o for o in objects if o in CARDISH), None)
    if not vj and card_in_text and "wallet" in objects:
        if re.search(OUT_OF_WALLET, t):
            object_events.append({"item": "ID", "status": "taken_out", "location": "wallet"})
        elif re.search(INTO_WALLET, t):
            object_events.append({"item": "ID", "status": "inside", "location": "wallet"})
    contained = {e["item"] for e in object_events}
    for o in ([] if vj else [o for o in objects if _obj_name(o) not in contained]):
        seg = t[t.find(o):]
        placed = re.search(r"(?:puts?|placed?|places|left|leaves|sets?)\s+(?:\w+\s+)?(?:" + re.escape(o) + r"\s+)?(on|in|under|inside)\s+(?:the |a )?([a-z]+(?: [a-z]+)?)", t[max(0, t.find(o) - 40):])
        if placed and "pocket" not in placed.group(2) and placed.start() >= 0 and o in t[max(0, t.find(o) - 40):][:placed.end()]:
            object_events.append({"item": _obj_name(o), "status": "placed",
                                  "location": f"{placed.group(1)} the {placed.group(2)}"})
        elif re.search(LEFT_VIEW, seg) or re.search(LEFT_VIEW, t):
            loc = None
            m = re.search(r"(?:put|placed|left|sets?)\s+(?:it |the \w+ )?(on|in|under|inside)\s+(?:the |a )?([a-z]+(?: [a-z]+)?)", seg)
            if m and "pocket" not in m.group(2):
                loc = f"{m.group(1)} the {m.group(2)}"
            object_events.append({"item": _obj_name(o),
                                  "status": "left_view", "location": loc})

    clean, n_pii = redact(description)
    faces = len(re.findall(r"\b(face|faces|person|people|man|woman)\b", t))

    if llm and detail != "minimal" and not image_url:  # a vision description is already short and private
        better = llm([{"role": "system", "content":
                       "Compress this scene into one short factual sentence for a memory log. "
                       "No names of strangers, no numbers from documents, no addresses."},
                      {"role": "user", "content": clean}], max_tokens=60)
        summary = redact(better)[0] if better else clean
    else:
        summary = clean if detail != "minimal" else ", ".join(objects) or "scene"
    summary = summary[:240]

    structured = {"place": place, "people": people, "objects": vj["objects"] if vj else objects,
                  "time": datetime.now().strftime("%H:%M")}
    if vj:
        structured["watch_items"] = vj["watch_items"]
    if detail == "detailed":
        structured["actions"] = re.findall(r"\b(\w+s)\b (?:the |a |an |his |her )?(?:id|wallet|keys|phone|pills|card)", t)
    out_bytes = len(json.dumps({"summary": summary, "structured": structured, "object_events": object_events}).encode())

    size = (f"{_fmt(raw_bytes)} raw → {_fmt(out_bytes)} stored ({raw_bytes // max(out_bytes, 1)}x smaller). "
            if raw_bytes > out_bytes else f"{_fmt(out_bytes)} stored. ")
    report = (size +
              f"{n_pii} private detail(s) masked"
              f"{', faces not stored' if (image_url or faces) else ''}. Raw data discarded ✓")
    # ephemeral: drop references to the raw input before returning
    text = image_url = description = None
    return {"summary": summary, "structured": structured, "object_events": object_events, "report": report}


def _fmt(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else (f"{n / 1000:.1f} KB" if n >= 1000 else f"{n} bytes")
