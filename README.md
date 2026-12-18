# Memento — an AI short-term memory

**Agents page with QR codes:** https://claude.ai/artifact/PkUWP2FmoeKb3jaiQox1xP · **Marketplace:** https://hackathons.crewbasecollective.com/marketplace (search "Memento")

Memento helps people with short-term memory loss: it remembers what happened and what people said,
asks at the right moment when it's about to lose track of something, and answers calmly when the user forgets.
It's built from **5 general-purpose Fetch.ai uAgents**, each usable on its own from ASI:One.

| Agent | File | Port | Reusable for |
|---|---|---|---|
| Conversation Router | `agents/conversation_router.py` | 8001 | Front door for any multi-agent app |
| Memory Store | `agents/memory_store.py` | 8002 | Reliable memory with corrections + confidence |
| Agentic Search | `agents/agentic_search.py` | 8003 | Multi-step search with visible reasoning |
| Access Guard | `agents/access_guard.py` | 8004 | Permissions, consent, PII redaction, audit log |
| Data Minimizer | `agents/data_minimizer.py` | 8005 | Shrink raw data + strip private details |

Flow: User ⇄ Router → Agentic Search ⇄ Memory Store → Access Guard → Router → User.
Camera/scene → Data Minimizer → Memory Store → (clarifying question) → Router → User.

## Run it (on your laptop)

```bash
cd memento
python -m venv venv && source venv/bin/activate      # Windows: just double-click setup_windows.bat then start_agents.bat
pip install -r requirements.txt
python setup_env.py      # creates .env with random agent seeds
python demo_local.py        # 1) offline check: whole demo in one process, no network
python print_addresses.py   # 2) your 5 agent addresses (needed for submission + marketplace)
python run_all.py           # 3) start all 5 agents (keep this terminal open + laptop awake)
```

Each agent prints an **Agent inspector** link. Open each one (5 total) → **Connect → Mailbox**.
They then appear in your Agentverse dashboard (agentverse.ai → Agents).

## Make them discoverable on ASI:One

For each agent on Agentverse: add a name, short description, README and keywords (see `LISTINGS.md`).
Then test in ASI:One chat by searching for the agent or pasting its address. **Talk to the Conversation Router**
for the full Memento experience.

## Try these messages (to the Conversation Router)

```
My sister is Aisha
Sam said Aisha is picking me up at 5 at the Market St entrance
[scene] Jasim holds his ID card, then slips it into his back pocket; ID no longer visible
back pocket
Who's picking me up?
Where's my ID?
Actually it's 5:30
What did my sister say?
I took my pill
I took my pill
friend: who's picking me up?
caregiver: summary
```

`caregiver:` / `friend:` / `family:` / `guardian:` prefixes simulate other people asking (Access Guard decides).
`[scene] ...` simulates a camera frame description; with `VISION_MODEL` set you can paste an image URL instead.

## Optional LLM

Everything works rule-based with no key. Set `LLM_API_KEY` in `.env` (ASI:One key from asi1.ai, or OpenAI with
`LLM_BASE_URL=https://api.openai.com/v1`) for nicer phrasing, LLM-based corrections and query decomposition.
For real images set `VISION_MODEL` (e.g. `gpt-4o-mini` with OpenAI).

## Plugging in marketplace buys

- Text-to-speech / speech-to-text → wrap the Router's replies / inputs
- Summarizer → in `core/memory.py` `daily_summary()`
- SMS / notification sender → send the caregiver a message from the Router when Memory flags a double pill
  or a repeated question
Credit each creator in the submission.

## Privacy

Raw audio/images are never stored — only minimized text. Short-term memories expire after 24h.
Every answer passes through Access Guard and is audit-logged. Corrections never overwrite history.
