"""Access Guard logic: role permissions, consent, PII redaction, audit log."""
import re
import time

DEFAULT_POLICY = {
    "user":      ["all"],
    "guardian":  ["all"],
    "caregiver": ["pills", "meals", "appointment", "location", "summary"],
    "family":    ["meals", "appointment", "location", "conversation", "summary"],
    "friend":    [],
}
FAMILY_ROLES = {"user", "guardian", "family"}

PII = [
    (r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]"),
    (r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", "[phone]"),
    (r"\b\d{3}-\d{2}-\d{4}\b", "[id-number]"),
    (r"\b(?:\d[ -]?){13,19}\b", "[card-number]"),
    (r"\b[A-Z]{1,2}\d{6,8}\b", "[id-number]"),
    (r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Dr|Drive|Ln|Lane|Way|Ct)\b\.?",
     "[address]"),
]


def redact(text: str, names: list | None = None) -> tuple:
    """Mask PII. Returns (clean_text, count)."""
    n = 0
    for pat, repl in PII:
        text, k = re.subn(pat, repl, text)
        n += k
    for name in names or []:
        text, k = re.subn(rf"\b{re.escape(name)}\b", "[name]", text)
        n += k
    return text, n


def data_type_of(text: str) -> str:
    t = text.lower()
    for typ, ws in {"pills": ["pill", "medicine", "meds", "dose"],
                    "meals": ["eat", "ate", "lunch", "dinner", "breakfast", "meal"],
                    "appointment": ["appointment", "pick", "doctor", "meeting"],
                    "location": ["where", "location", "pocket", "put"],
                    "summary": ["summary", "today", "day"]}.items():
        if any(w in t for w in ws):
            return typ
    return "conversation"


class Guard:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.policy = data.get("policy", {k: list(v) for k, v in DEFAULT_POLICY.items()})
        self.consent = data.get("consent", {"recording": True, "share_with_caregiver": True})
        self.audit = data.get("audit", [])

    def to_dict(self):
        return {"policy": self.policy, "consent": self.consent, "audit": self.audit[-500:]}

    def check(self, requester: str, data_type: str, text: str | None = None, names=None) -> dict:
        role = requester.lower()
        allowed_types = self.policy.get(role, [])
        allowed = "all" in allowed_types or data_type in allowed_types
        if role == "caregiver" and not self.consent.get("share_with_caregiver", True):
            allowed = False
        reason = (f"{role} may see {data_type}" if allowed
                  else f"{role} is not allowed to see {data_type}")
        redacted = None
        if allowed and text is not None:
            redacted = text if role in FAMILY_ROLES else redact(text, names)[0]
        self.audit.append({"time": time.time(), "requester": role, "data_type": data_type,
                           "allowed": allowed})
        return {"allowed": allowed, "reason": reason, "redacted_text": redacted}

    def set_role(self, role: str, types: list):
        self.policy[role.lower()] = types

    def audit_text(self, n=10) -> str:
        if not self.audit:
            return "Audit log is empty."
        rows = [f"- {time.strftime('%H:%M', time.localtime(a['time']))} {a['requester']} asked for "
                f"{a['data_type']}: {'allowed' if a['allowed'] else 'denied'}" for a in self.audit[-n:]]
        return "Recent access:\n" + "\n".join(rows)
