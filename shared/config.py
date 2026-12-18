"""Shared settings: agent seeds, ports, addresses and the optional LLM client."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

from uagents.crypto import Identity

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


def address(name: str) -> str:
    """Agent addresses come from their seeds, so every agent can find the others."""
    return Identity.from_seed(seed(name), 0).address


# ---------- Optional LLM (OpenAI-compatible: ASI:One, OpenAI, etc.) ----------
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.asi1.ai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "asi1-mini")
VISION_MODEL = os.getenv("VISION_MODEL", "")  # e.g. gpt-4o-mini via OpenAI; empty = no image support


def llm(messages, model=None, max_tokens=300):
    """Return the LLM's text, or None if no key is set or the call fails.
    Every agent works without an LLM using rule-based fallbacks."""
    if not LLM_API_KEY:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
        r = client.chat.completions.create(
            model=model or LLM_MODEL, messages=messages, max_tokens=max_tokens, temperature=0.2
        )
        return (r.choices[0].message.content or "").strip()
    except Exception as e:  # never crash an agent because the LLM is down
        print(f"[llm] call failed: {e}")
        return None

# Show Agentic Search's reasoning steps in replies (great for the demo video)
SHOW_STEPS = os.getenv("SHOW_STEPS", "true").lower() == "true"
