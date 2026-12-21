"""Shared settings: agent seeds, ports, addresses and the optional LLM client.

Two modes:
- local (start_agents.bat): addresses come from the seeds in .env.
- Agentverse hosted: the bundle built by tools/build_hosted.py contains memento_addresses.py; addresses are read
  from it (hosted agents get their address from Agentverse, there are no seeds), and keys come from the agent's
  secrets / environment variables (Agent Settings).

The local demo page can use either set of workers (DEMO_TARGET):
- local (default): all 5 agents run on this laptop.
- hosted: only the Conversation Router runs here (the page needs its REST endpoints); Memory Store, Agentic Search,
  Access Guard and Data Minimizer are the hosted agents from hosted/addresses.json. They reply to the local Router
  through its Agentverse mailbox."""
import os

try:
    import memento_addresses as _hosted  # only exists inside an Agentverse hosted bundle
    HOSTED = True
except ImportError:
    _hosted = None
    HOSTED = False

if not HOSTED and os.getenv("MEMENTO_NO_DOTENV") != "1":  # tests set MEMENTO_NO_DOTENV=1 to ignore .env
    try:
        from pathlib import Path
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    except ImportError:
        pass

AGENTS = {
    "router":    {"port": 8001, "seed_env": "ROUTER_SEED"},
    "memory":    {"port": 8002, "seed_env": "MEMORY_SEED"},
    "search":    {"port": 8003, "seed_env": "SEARCH_SEED"},
    "guard":     {"port": 8004, "seed_env": "GUARD_SEED"},
    "minimizer": {"port": 8005, "seed_env": "MINIMIZER_SEED"},
}


def seed(name: str) -> str:
    s = os.getenv(AGENTS[name]["seed_env"])
    if not s:
        raise SystemExit(f"Missing {AGENTS[name]['seed_env']} in .env (see .env.example)")
    return s


def port(name: str) -> int:
    return AGENTS[name]["port"]


DEMO_TARGET = os.getenv("DEMO_TARGET", "local").split("#")[0].strip().lower()
if DEMO_TARGET not in ("local", "hosted"):
    DEMO_TARGET = "local"
HOSTED_KEYS = {"router": "conversation_router", "memory": "memory_store", "search": "agentic_search",
               "guard": "access_guard", "minimizer": "data_minimizer"}  # config name -> name in addresses.json
_hosted_json = None


def hosted_addresses() -> dict:
    """hosted/addresses.json from the repo (local machine only)."""
    global _hosted_json
    if _hosted_json is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent / "hosted" / "addresses.json"
        _hosted_json = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return _hosted_json


def runs_here(name: str) -> bool:
    """Is this agent a process on this machine? (DEMO_TARGET=hosted: only the Router.)"""
    return not HOSTED and (DEMO_TARGET == "local" or name == "router")


def address(name: str) -> str:
    """Local: addresses come from the seeds, so every agent can find the others.
    DEMO_TARGET=hosted: the 4 workers are the hosted agents (hosted/addresses.json); the Router stays seed-based.
    Hosted: addresses are read from memento_addresses.py (filled in after creating the hosted agents)."""
    if HOSTED:
        return _hosted.ADDRESSES.get(name, "")
    if not runs_here(name):
        a = hosted_addresses().get("agents", {}).get(HOSTED_KEYS[name], "")
        if not a:
            raise SystemExit(f"DEMO_TARGET=hosted but hosted/addresses.json has no address for {HOSTED_KEYS[name]}")
        return a
    from uagents.crypto import Identity
    return Identity.from_seed(seed(name), 0).address


def router_addresses() -> set:
    """Routers Memory Store trusts (questions ride on their acks; only they may reset the memory).
    Hosted: the hosted Router and the laptop's Router (local_router in hosted/addresses.json, for the demo page)."""
    if HOSTED:
        return {a for a in (_hosted.ADDRESSES.get("router"), getattr(_hosted, "LOCAL_ROUTER", "")) if a}
    return {address("router")}


# ---------- Optional LLM (OpenAI-compatible: ASI:One, OpenAI, etc.) ----------
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.asi1.ai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "asi1-mini")
VISION_MODEL = os.getenv("VISION_MODEL", "")  # e.g. gpt-4o-mini via OpenAI; empty = no image support
# Vision = a real vision model only: VISION_MODEL + a key. The key is VISION_API_KEY if set (keeps the text LLM
# off), otherwise LLM_API_KEY. An OpenAI-style key ("sk-...") goes to OpenAI unless VISION_BASE_URL says otherwise.
VISION_API_KEY = os.getenv("VISION_API_KEY", "") or LLM_API_KEY
if LLM_API_KEY.startswith("sk-") and "asi1.ai" in LLM_BASE_URL and not os.getenv("VISION_API_KEY"):
    # An OpenAI key with the ASI:One URL: every text call would fail. Use the key for vision only;
    # the text features stay rule-based (set LLM_BASE_URL + LLM_MODEL for OpenAI to use it for text too).
    print("[config] LLM_API_KEY is an OpenAI-style key but LLM_BASE_URL is ASI:One -> using it for vision "
          "and the small JSON parsers (PARSE_MODEL); other text features stay rule-based")
    LLM_API_KEY = ""
VISION_BASE_URL = os.getenv("VISION_BASE_URL", "") or (
    "https://api.openai.com/v1" if (os.getenv("VISION_API_KEY") or VISION_API_KEY.startswith("sk-")) else LLM_BASE_URL)


# Small strict-JSON parsers (clarify answers, item moves, question understanding). They use the text LLM if it is
# on, otherwise an OpenAI key from LLM_API_KEY/VISION_API_KEY with PARSE_MODEL. Rule-based code is the fallback.
if LLM_API_KEY:
    PARSE_KEY, PARSE_BASE_URL, PARSE_MODEL = LLM_API_KEY, LLM_BASE_URL, os.getenv("PARSE_MODEL", "") or LLM_MODEL
elif VISION_API_KEY.startswith("sk-") or os.getenv("PARSE_MODEL"):
    PARSE_KEY, PARSE_BASE_URL = VISION_API_KEY, VISION_BASE_URL
    PARSE_MODEL = os.getenv("PARSE_MODEL", "") or "gpt-4o-mini"
else:
    PARSE_KEY = PARSE_BASE_URL = PARSE_MODEL = ""
if os.getenv("PARSE_LLM", "true").lower() == "false":
    PARSE_KEY = ""
PARSE_TIMEOUT = float(os.getenv("PARSE_TIMEOUT", "6"))


def parse_json(system: str, user: str, max_tokens: int = 120):
    """Ask the LLM for one strict JSON object (temperature 0, short timeout). Returns a dict, or None
    (no key, timeout, bad JSON): the caller then uses its rule-based fallback."""
    if not PARSE_KEY:
        return None
    import json
    out = llm([{"role": "system", "content": system}, {"role": "user", "content": user}], model=PARSE_MODEL,
              max_tokens=max_tokens, api_key=PARSE_KEY, base_url=PARSE_BASE_URL, temperature=0, json_mode=True,
              timeout=PARSE_TIMEOUT)
    try:
        d = json.loads(out) if out else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def parse_llm(messages, max_tokens: int = 5):
    """Plain-text answer from the parser model (temperature 0, short timeout), e.g. a one-word intent. None on failure."""
    if not PARSE_KEY:
        return None
    return llm(messages, model=PARSE_MODEL, max_tokens=max_tokens, api_key=PARSE_KEY, base_url=PARSE_BASE_URL,
               temperature=0, timeout=PARSE_TIMEOUT)


def vision_ready() -> bool:
    return bool(VISION_API_KEY and VISION_MODEL)


# DEMO_TARGET=hosted: does the HOSTED Data Minimizer have a vision key (VISION_* added as Agentverse secrets)?
# The laptop can't see the hosted agent's secrets, so you say so here. false = the page asks for a text description.
HOSTED_VISION = os.getenv("HOSTED_VISION", "false").split("#")[0].strip().lower() == "true"


def demo_vision() -> bool:
    """Can the Data Minimizer the demo page talks to describe images?"""
    return HOSTED_VISION if DEMO_TARGET == "hosted" else vision_ready()


def llm(messages, model=None, max_tokens=300, api_key=None, base_url=None, temperature=0.2, json_mode=False,
        timeout=20):
    """Return the LLM's text, or None if no key is set or the call fails.
    Every agent works without an LLM using rule-based fallbacks."""
    if not (api_key or LLM_API_KEY):
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key or LLM_API_KEY, base_url=base_url or LLM_BASE_URL, timeout=timeout,
                        max_retries=0 if timeout < 10 else 2)
        extra = {"response_format": {"type": "json_object"}} if json_mode else {}
        r = client.chat.completions.create(
            model=model or LLM_MODEL, messages=messages, max_tokens=max_tokens, temperature=temperature, **extra
        )
        return (r.choices[0].message.content or "").strip()
    except Exception as e:  # never crash an agent because the LLM is down
        print(f"[llm] call failed: {e}")
        return None

# ---------- Agents bought from other builders on the AgentVerse Winterhack marketplace ----------
# Addresses are public (not secrets). Empty address = that hook is off and Memento uses its own answer.
BOUGHT = {
    "scam": {"name": "Scam Sender Checker", "seller": "siddharthhtyagi", "env": "SCAM_AGENT",
             "does": "Checks a phone number, email or website from a call or message the user describes, "
                     "so Memento can warn them calmly and alert their caregiver."},
    "summary": {"name": "AgentDoc", "seller": "hyunhomon", "env": "SUMMARY_AGENT",
                "does": "Turns today's memory log (already redacted by Access Guard) into a short summary "
                        "for the caregiver."},
    "timeline": {"name": "DEADLINEDESK", "seller": os.getenv("TIMELINE_SELLER", ""), "env": "TIMELINE_AGENT",
                 "does": "Turns today's appointments and pickups into a simple timeline: "
                         "\"What's my day look like?\""},
}
for _b in BOUGHT.values():
    _b["address"] = os.getenv(_b["env"], "").split("#")[0].strip()
for _k, _b in BOUGHT.items():
    if HOSTED and not _b["address"]:
        _b["address"] = (getattr(_hosted, "BOUGHT", {}) or {}).get(_k, "")
EXTERNAL_TIMEOUT = float(os.getenv("EXTERNAL_TIMEOUT", "15"))

# Show Agentic Search's reasoning steps in replies (great for the demo video)
SHOW_STEPS = os.getenv("SHOW_STEPS", "true").lower() == "true"

# Time zone for showing times and deciding what "today" is: TIMEZONE (default America/Los_Angeles), or the
# fixed TIMEZONE_OFFSET (hours, default -8) if zoneinfo isn't available. Stored times stay Unix timestamps.
from core.clock import TZ_LABEL as TIMEZONE_IN_USE  # noqa: E402
if HOSTED:
    print(f"[config] time zone: {TIMEZONE_IN_USE}")  # shows in the Agentverse logs


# ---------- Local fast path ----------
# All 5 agents usually run on the same machine. Messages between them then go straight to
# http://127.0.0.1:<port>/submit instead of through the Agentverse mailbox (≈2 s saved per hop).
# Everyone else (ASI:One users, other teams' agents) is still resolved the normal way.
LOCAL_FAST = os.getenv("LOCAL_FAST", "true").lower() == "true"


def resolver():
    if not LOCAL_FAST:
        return None  # uAgents default
    from uagents.resolver import GlobalResolver, Resolver

    class LocalFirstResolver(Resolver):
        def __init__(self):  # only agents that run on this machine (DEMO_TARGET=hosted: just the Router)
            self.local = {address(n): f"http://127.0.0.1:{a['port']}/submit" for n, a in AGENTS.items()
                          if runs_here(n)}
            self.fallback = GlobalResolver()

        async def resolve(self, destination: str):
            addr = destination.split("://")[-1]
            if addr in self.local:
                return addr, [self.local[addr]]
            return await self.fallback.resolve(destination)

    return LocalFirstResolver()
