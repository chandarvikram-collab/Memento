"""Conversation Router logic: intent classification, requester role, tone."""
import re

ROLE_PREFIX = r"^\s*(?:as\s+)?(caregiver|guardian|family|friend)\s*[:,-]\s*"


def split_role(text: str) -> tuple:
    """'caregiver: did she eat?' -> ('caregiver', 'did she eat?'). Default requester is the user."""
    m = re.match(ROLE_PREFIX, text, re.I)
    if m:
        return m.group(1).lower(), text[m.end():].strip()
    return "user", text.strip()


def classify(text: str, llm=None) -> str:
    """Returns one of: scene, correction, question, admin, log, smalltalk."""
    t = text.strip().lower()
    if t.startswith(("[scene]", "scene:", "[image]")) or re.match(r"^(https?://|data:image)", t):
        return "scene"
    if re.match(r"^(summary|daily summary|audit|show audit|who accessed)", t):
        return "admin"
    if re.match(r"^(actually|no,|no |correction|wait,? it was|that's wrong|it was not|it wasn't)", t):
        return "correction"
    if t in {"hi", "hello", "hey", "thanks", "thank you", "ok", "okay"}:
        return "smalltalk"
    if t.endswith("?") or re.match(r"^(what|who|where|when|did|do|have|has|is|was|why|how|can you tell)\b", t):
        return "question"
    if llm:
        out = llm([{"role": "system", "content":
                    "Classify the message as exactly one word: log, question, correction, smalltalk."},
                   {"role": "user", "content": text}], max_tokens=3)
        if out and out.strip().lower() in {"log", "question", "correction", "smalltalk"}:
            return out.strip().lower()
    return "log"


SMALLTALK = "Hi, I'm here. You can tell me things to remember, or ask me what happened."


class AnswerCache:
    """Same question → same words, so repeats feel calm and consistent."""

    def __init__(self):
        self.cache = {}

    @staticmethod
    def key(q: str) -> str:
        return re.sub(r"[^a-z ]", "", q.lower()).strip()

    def get(self, q):
        return self.cache.get(self.key(q))

    def put(self, q, a):
        self.cache[self.key(q)] = a

    def clear(self):
        self.cache.clear()
