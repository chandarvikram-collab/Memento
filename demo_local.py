"""Runs the whole Memento demo in one process, no network, no agents.
Use it to check the logic: python demo_local.py"""
from core.guard import Guard, data_type_of
from core.memory import MemoryBook
from core.minimizer import minimize
from core.router import AnswerCache, classify, split_role
from core.search import answer

book, guard, cache = MemoryBook(), Guard(), AnswerCache()
pending = {}


def say(text):
    print(f"\nUSER: {text}")
    role, msg = split_role(text)
    if "item" in pending and role == "user":
        item = pending.pop("item")
        print("MEMENTO:", book.confirm(item, msg)); cache.clear(); return
    intent = classify(msg)
    if intent == "scene":
        r = minimize(text=msg.split("]", 1)[-1])
        print("  [minimizer]", r["report"])
        for oe in r["object_events"]:
            q = book.object_event(oe["item"], oe["status"], oe["location"])
            if q:
                pending["item"] = oe["item"]
                print("MEMENTO:", q)
        return
    if intent == "question":
        if role == "user" and cache.get(msg):
            print("MEMENTO:", cache.get(msg), "(same words as before)"); return
        r = answer(book, msg)
        for s in r["steps"]:
            print("  [search]", s)
        d = guard.check(role, data_type_of(msg), r["answer"])  # one check: nothing leaves without approval
        if not d["allowed"]:
            print("MEMENTO: Sorry, that information isn't shared with you."); return
        out = d["redacted_text"]
        if role == "user" and not r["needs_clarification"]:
            cache.put(msg, out)
        print("MEMENTO:", out); return
    if intent == "correction":
        print("MEMENTO:", book.correct(msg)); cache.clear(); return
    if intent == "admin":
        print("MEMENTO:", guard.audit_text() if "audit" in msg.lower() else book.daily_summary()); return
    if intent == "smalltalk":
        print("MEMENTO: Hi, I'm here."); return
    print("MEMENTO:", book.log(msg)); cache.clear()


for line in [
    "My name is Jasim",
    "My sister is Aisha",
    "Sam said Aisha is picking me up at 5 at the Market St entrance, bring your blue bag",
    "Dr. Lee said call 408-555-1234 to reschedule",
    "[scene] Jasim holds his ID card, then slips it into his back pocket; ID no longer visible",
    "back pocket",
    "I took my pill",
    "I took my pill",
    "Who's picking me up?",
    "Who's picking me up?",
    "What did my sister say?",
    "Where's my ID?",
    "Actually it's 5:30",
    "Who's picking me up?",
    "Did I take my pill and where's my ID?",
    "What did the mailman say?",
    "caregiver: did I take my pill?",
    "friend: who's picking me up?",
    "caregiver: what did Dr. Lee say?",
    "audit",
    "summary",
]:
    say(line)
