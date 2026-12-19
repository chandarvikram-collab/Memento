"""Conversation Router logic: intent classification, requester role, tone."""
import re

ROLE_PREFIX = r"^\s*(?:as\s+)?(caregiver|guardian|family|friend)\s*[:,-]\s*"


def split_role(text: str) -> tuple:
    """'caregiver: did she eat?' -> ('caregiver', 'did she eat?'). Default requester is the user."""
    m = re.match(ROLE_PREFIX, text, re.I)
    if m:
        return m.group(1).lower(), text[m.end():].strip()
    return "user", text.strip()


QUESTION_START = re.compile(
    r"^(?:(?:what|who|where|when|how|why|which)(?:'s|’s|s|'re|re| is| are| was| were| did| do| does)?\b"
    r"|(?:did|do|does|have|has|is|was|are|were|can|could|will|would)\s+(?:i|you|my|we|he|she|they|it|someone|anyone)\b"
    r"|(?:do you know|can you tell|tell me|any idea|remind me)\b)", re.I)
INTENT_SYSTEM = (
    "Classify the user's message to a memory assistant as exactly one word:\n"
    "question = asks for information (even without a question mark, e.g. 'wheres my phone', 'what is on the table');\n"
    "correction = fixes something said before (e.g. 'actually it's 5:30');\n"
    "smalltalk = greeting or thanks only;\n"
    "log = tells something to remember, or answers a question (e.g. 'back pocket', 'its on the table').\n"
    "Reply with only the word.")
LLM_INTENTS = {"log", "question", "correction", "smalltalk"}


def classify_rules(text: str) -> str:
    t = text.strip().lower().replace("’", "'")
    if re.match(r"^(actually|no,|no |correction|wait,? it was|that's wrong|it was not|it wasn't)", t):
        return "correction"
    if t.strip(" .!") in {"hi", "hello", "hey", "thanks", "thank you", "ok", "okay"}:
        return "smalltalk"
    if t.endswith("?") or QUESTION_START.match(t):
        return "question"
    return "log"


def classify(text: str, llm=None) -> str:
    """Returns one of: scene, correction, question, admin, log, smalltalk.
    Scenes and admin commands are fixed patterns; everything else asks the LLM for one word first
    (temperature 0) and falls back to the rules."""
    t = text.strip().lower()
    if t.startswith(("[scene]", "scene:", "[image]")) or re.match(r"^(https?://|data:image)", t):
        return "scene"
    if re.match(r"^(summary|daily summary|audit|show audit|who accessed)", t):
        return "admin"
    if llm and len(t) < 400:
        out = llm([{"role": "system", "content": INTENT_SYSTEM}, {"role": "user", "content": text}], max_tokens=3)
        w = re.sub(r"[^a-z]", "", (out or "").lower())
        if w in LLM_INTENTS:
            return w
    return classify_rules(text)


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
