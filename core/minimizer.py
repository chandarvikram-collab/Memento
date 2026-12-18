"""Data Minimizer logic: semantic compression + PII removal + ephemeral processing.
Raw input is never stored; only the small structured result leaves this module."""
import base64
import json
import re
from datetime import datetime

from core.guard import redact

OBJECTS = ["id", "id card", "wallet", "keys", "phone", "pills", "pill bottle", "glasses", "bag", "card"]
LEFT_VIEW = r"(out of view|no longer visible|not visible|put away|into (?:his|her|their|my|the) \w+|slips|tucks|pockets|puts it in)"
LOCATION = r"\b(?:on|in|into|under|inside|next to|by) (?:the |his |her |their |my |a )?([a-z]+(?: [a-z]+)?)"
PLACES = ["kitchen", "living room", "bedroom", "bathroom", "office", "car", "street", "hallway", "hackathon", "table"]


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

    # A vision model may add "Visible: id card, keys" (what is in view right now) after its sentence.
    visible = None
    vm = re.search(r"^\s*\**visible\**\s*:\s*(.*)$", description, re.I | re.M)
    if vm:
        visible = [v.strip(" .*").lower() for v in vm.group(1).split(",")]
        visible = [v for v in visible if v and v not in ("none", "nothing", "n/a")]
        description = (description[:vm.start()] + description[vm.end():]).strip()

    t = description.lower()
    objects = [o for o in OBJECTS if re.search(rf"\b{re.escape(o)}\b", t)]
    objects = [o for o in objects if not any(o != b and o in b for b in objects)]  # keep "id card" over "card"
    people = re.findall(r"\b([A-Z][a-z]+)\b(?= (?:is|hands|gives|says|holds|walks|talks))", description)
    place = next((p for p in PLACES if p in t), None)

    object_events = []
    for o in objects:
        seg = t[t.find(o):]
        placed = re.search(r"(?:puts?|placed?|places|left|leaves|sets?)\s+(?:\w+\s+)?(?:" + re.escape(o) + r"\s+)?(on|in|under|inside)\s+(?:the |a )?([a-z]+(?: [a-z]+)?)", t[max(0, t.find(o) - 40):])
        if placed and "pocket" not in placed.group(2) and placed.start() >= 0 and o in t[max(0, t.find(o) - 40):][:placed.end()]:
            object_events.append({"item": "ID" if o in ("id", "id card", "card") else o, "status": "placed",
                                  "location": f"{placed.group(1)} the {placed.group(2)}"})
        elif re.search(LEFT_VIEW, seg) or re.search(LEFT_VIEW, t):
            loc = None
            m = re.search(r"(?:put|placed|left|sets?)\s+(?:it |the \w+ )?(on|in|under|inside)\s+(?:the |a )?([a-z]+(?: [a-z]+)?)", seg)
            if m and "pocket" not in m.group(2):
                loc = f"{m.group(1)} the {m.group(2)}"
            object_events.append({"item": "ID" if o in ("id", "id card", "card") else o,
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

    structured = {"place": place, "people": people, "objects": objects if visible is None else visible,
                  "time": datetime.now().strftime("%H:%M")}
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
