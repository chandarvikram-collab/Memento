"""Hosted-agent readiness test: every agent must work when its module is reloaded before EVERY message
(Agentverse hosted agents reset module globals after each invocation; only ctx.storage survives).

Runs the real agent handlers of all 5 agents in one process with a fake message bus, fake per-agent storage
and fake bought agents, and plays the demo script (the lines from demo_local.py plus the scam, timeline and
summary hooks) twice:
  1. normal: modules imported once (like the local agents)
  2. fresh:  every agent module is reloaded before every handler call (like hosted agents)
Both runs must give the same replies, and the replies must say what the demo expects.

Run:  python tests/test_fresh_process.py      (also works with pytest)
"""
import asyncio
import copy
import importlib
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Deterministic, offline: no LLM, no vision; fake bought agents; short timeout for the one that never answers.
FAKE_SCAM = "agent1qfakescamcheckerxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
FAKE_DOC = "agent1qfakeagentdocxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
FAKE_TIMELINE = "agent1qfaketimelinexxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"  # never answers
os.environ.update(LLM_API_KEY="", VISION_API_KEY="", VISION_MODEL="", PARSE_LLM="false", PARSE_MODEL="",
                  SCAM_AGENT=FAKE_SCAM, SUMMARY_AGENT=FAKE_DOC, TIMELINE_AGENT=FAKE_TIMELINE,
                  EXTERNAL_TIMEOUT="0.3", SHOW_STEPS="false", EXT_LOG="off", CLARIFY_COOLDOWN_SECONDS="900")
logging.disable(logging.CRITICAL)

import uagents  # noqa: E402


class FakeAgent:
    """Records handlers instead of running a real agent (the hosted platform provides `agent` the same way)."""

    def __init__(self, *args, name=None, **kwargs):
        self.name, self.handlers, self.intervals, self.rest = name, {}, [], {}

    def on_message(self, model, **kw):
        def deco(fn):
            self.handlers[model] = fn
            return fn
        return deco

    def on_interval(self, period=None, **kw):
        def deco(fn):
            self.intervals.append(fn)
            return fn
        return deco

    def on_rest_post(self, path, model_in, model_out):
        def deco(fn):
            self.rest[path] = fn
            return fn
        return deco

    def include(self, protocol, **kw):
        pass


uagents.Agent = FakeAgent

from shared import config  # noqa: E402
from shared.chat import make_reply, text_of  # noqa: E402
from uagents_core.contrib.protocols.chat import ChatMessage  # noqa: E402

MODULES = {"router": "agents.conversation_router", "memory": "agents.memory_store", "search": "agents.agentic_search",
           "guard": "agents.access_guard", "minimizer": "agents.data_minimizer"}
ADDR = {name: config.address(name) for name in MODULES}
NAME_OF = {a: n for n, a in ADDR.items()}
USER = "agent1qtestuserxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"


class Storage:
    """Like agent storage: values survive reloads; stored as copies (nothing shared by reference)."""

    def __init__(self):
        self.data = {}

    def get(self, key):
        return copy.deepcopy(self.data.get(key))

    def set(self, key, value):
        json.dumps(value)  # must be JSON-serializable, as in real storage
        self.data[key] = copy.deepcopy(value)


class Ctx:
    def __init__(self, world, me):
        self.world, self.me = world, me
        self.storage = world.storage[me]
        self.logger = logging.getLogger(me)

    async def send(self, to, msg):
        self.world.bus.append((ADDR[self.me], to, msg))


class World:
    def __init__(self, fresh: bool):
        self.fresh = fresh
        self.storage = {n: Storage() for n in MODULES}
        self.bus, self.replies, self.ext_seen = [], [], []
        self.mods = {n: importlib.import_module(m) for n, m in MODULES.items()}
        self.reloads = 0

    def mod(self, name):
        if self.fresh:  # a brand-new process: every module global is gone
            self.mods[name] = importlib.reload(self.mods[name])
            self.reloads += 1
        return self.mods[name]

    async def pump(self):
        while self.bus:
            frm, to, msg = self.bus.pop(0)
            if to == USER:
                self.replies.append(text_of(msg))
                continue
            if to in (FAKE_SCAM, FAKE_DOC, FAKE_TIMELINE):
                text = text_of(msg)
                self.ext_seen.append((to, text))
                if to == FAKE_SCAM:
                    answer = "HIGH RISK: this number is linked to bank impersonation scams"
                elif to == FAKE_DOC:
                    answer = json.dumps({"ok": True, "agent": "AgentDoc", "result": {"summary": [
                        {"text": line.strip("- ")} for line in text.splitlines() if line.strip()][:3]}})
                else:
                    continue  # the timeline agent never answers: the router must fall back
                self.bus.append((to, ADDR["router"], make_reply(answer, end=False)))
                continue
            name = NAME_OF[to]
            mod = self.mod(name)
            ctx = Ctx(self, name)
            if isinstance(msg, ChatMessage):
                out = await mod.on_chat(ctx, frm, text_of(msg))
                if out:
                    self.bus.append((to, frm, make_reply(out)))
            else:
                await mod.agent.handlers[type(msg)](ctx, frm, msg)

    async def tick(self):
        """Run the Router's interval handlers (bought-agent timeouts)."""
        for fn in self.mod("router").agent.intervals:
            await fn(Ctx(self, "router"))
        await self.pump()

    async def say(self, text):
        start = len(self.replies)
        out = await self.mod("router").on_chat(Ctx(self, "router"), USER, text)
        if out:
            self.replies.append(out)
        await self.pump()
        if any(j.get("ext") for j in json.loads(self.storage["router"].data.get("jobs", "{}")).values()):
            time.sleep(float(os.environ["EXTERNAL_TIMEOUT"]) + 0.05)
            await self.tick()
        return self.replies[start:]


SCRIPT = [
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
    # hooks to bought agents
    "Someone called from 408-555-0199 saying my bank account is locked",
    "What's my day look like?",
    "caregiver: summary",
]

EXPECT = {  # line index -> pattern the reply must match
    1: r"sister is Aisha",
    3: r"I'll remember that",                       # a doctor's note is NOT a scam report
    4: r"where did you just put your ID\?",
    5: r"Your ID is in your back pocket",
    7: r"already logged your pill",
    8: r"Aisha is picking you up at 5\b",
    9: r"Aisha is picking you up at 5\b",           # same question -> same calm words
    11: r"Your ID is in your back pocket",
    12: r"Updated\..*5:30",
    13: r"5:30",
    15: r"don't have anything recorded",
    17: r"isn't shared with you",
    19: r"That looks like a scam\. Don't call back",
    20: r"Here's your day",                         # timeline agent never answers -> our own list
    21: r"Summary by AgentDoc",
}


def normalize(replies):
    return [re.sub(r"\b\d{1,2}:\d{2} [AP]M\b", "<time>", r) for r in replies]


async def play(fresh: bool):
    for name in MODULES:  # start every run from freshly imported modules
        importlib.reload(importlib.import_module(MODULES[name]))
    w = World(fresh)
    out = []
    for line in SCRIPT:
        out.append(normalize(await w.say(line)))
    return w, out


def test_fresh_process():
    normal_world, normal = asyncio.run(play(fresh=False))
    fresh_world, fresh = asyncio.run(play(fresh=True))
    for i, (line, a, b) in enumerate(zip(SCRIPT, normal, fresh)):
        assert a == b, f"line {i} {line!r}: normal {a} != fresh {b}"
        if i in EXPECT:
            assert any(re.search(EXPECT[i], r) for r in b), f"line {i} {line!r}: {b} doesn't match {EXPECT[i]!r}"
    assert fresh_world.reloads > 100, "fresh mode must reload modules before every handler call"
    assert (FAKE_SCAM, "Bank: 408-555-0199") in fresh_world.ext_seen
    jobs = json.loads(fresh_world.storage["router"].data.get("jobs", "{}"))
    assert not jobs, f"jobs left behind: {jobs}"
    # times are shown in the user's time zone, not the server's (hosted agents run on UTC)
    from core import clock
    assert clock.hhmm(1797813480) == "4:38 PM" and clock.day(1797813480) == "2026-12-20", clock.TZ_LABEL
    return fresh_world, fresh


def test_reset_only_from_router():
    """ResetMemory clears the Memory Store only when one of our Routers sends it (demo page "Reset demo")."""
    from shared.models import ResetMemory

    def events(w):
        return len(json.loads(w.storage["memory"].data.get("book") or "{}").get("events", []))

    async def run():
        for name in MODULES:
            importlib.reload(importlib.import_module(MODULES[name]))
        w = World(fresh=True)
        await w.say("My sister is Aisha")
        await w.say("I took my pill")
        before = events(w)
        assert before > 0
        w.bus.append((USER, ADDR["memory"], ResetMemory(request_id="stranger")))  # not a Router: ignored
        await w.pump()
        assert events(w) == before, "a stranger must not be able to wipe the memory"
        w.bus.append((ADDR["router"], ADDR["memory"], ResetMemory(request_id="ours")))
        await w.pump()
        assert events(w) == 0, "the Router's reset must clear the memory"
    asyncio.run(run())


def test_demo_target_hosted():
    """DEMO_TARGET=hosted: the 4 workers are the hosted agents, the Router stays seed-based and is the only
    agent the LOCAL_FAST resolver maps to 127.0.0.1."""
    import subprocess
    code = ("import json; from shared import config as c; r = c.resolver(); "
            "print(json.dumps({'a': {n: c.address(n) for n in c.AGENTS}, 'local': sorted(r.local.values()), "
            "'target': c.DEMO_TARGET, 'trusted': sorted(c.router_addresses())}))")
    out = {}
    for target in ("local", "hosted"):
        env = dict(os.environ, DEMO_TARGET=target, LOCAL_FAST="true", MEMENTO_NO_DOTENV="1")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        out[target] = json.loads(r.stdout.strip().splitlines()[-1])
    hosted = json.loads((ROOT / "hosted" / "addresses.json").read_text(encoding="utf-8"))["agents"]
    loc, hos = out["local"], out["hosted"]
    assert hos["target"] == "hosted" and loc["target"] == "local"
    assert hos["a"]["router"] == loc["a"]["router"], "the Router keeps its seed address"
    for n, key in (("memory", "memory_store"), ("search", "agentic_search"), ("guard", "access_guard"),
                   ("minimizer", "data_minimizer")):
        assert hos["a"][n] == hosted[key], n
        assert loc["a"][n] != hosted[key], n
    assert hos["local"] == ["http://127.0.0.1:8001/submit"], hos["local"]
    assert len(loc["local"]) == 5
    assert hos["trusted"] == [loc["a"]["router"]]


if __name__ == "__main__":
    test_reset_only_from_router()
    test_demo_target_hosted()
    print("PASS: reset only from our Router; DEMO_TARGET=hosted resolves the 4 hosted workers, Router stays local.")
    world, replies = test_fresh_process()
    for line, r in zip(SCRIPT, replies):
        print(f"USER: {line}\n  MEMENTO: {' | '.join(x.replace(chr(10), ' / ') for x in r)}")
    print(f"\nPASS: same replies with modules reloaded before every handler call ({world.reloads} reloads), "
          f"all {len(EXPECT)} expectations met, no jobs left behind.")
