"""Shared word lists and item names, used by memory.py and understand.py.
(Kept separate so those two modules never import each other: Agentverse hosted agents reject circular imports.)"""
import re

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

RELATIONS = ["sister", "brother", "mom", "mother", "dad", "father", "wife", "husband",
             "son", "daughter", "friend", "caregiver", "doctor", "nurse", "neighbor", "partner"]



def canon_item(name: str | None) -> str | None:
    """'my Driver's License' -> 'id'. Unknown names are returned cleaned (so 'umbrella' still works)."""
    if not name:
        return None
    n = re.sub(r"^(my|the|a|your)\s+", "", name.strip().lower().strip(" .?!")).replace("’", "'")
    return _CANON.get(n) or _CANON.get(n.rstrip("s")) or n



def item_label(key: str) -> str:
    return "ID" if key == "id" else key
