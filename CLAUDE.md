# Memento — context for Claude Code

Team project at **AgentVerse Winterhack** (Fetch.ai hackathon, AWS Builder Loft SF, Dec 18 2026).
Memento is an AI short-term memory for people with short-term memory loss: it remembers what happened and
what people said, asks at the right moment when it's about to lose track of something, and answers calmly
when the user forgets. Built from 5 general-purpose Fetch.ai uAgents that other teams can also buy.

## Hackathon rules that matter
- Must use Fetch.ai: 3+ agents built with **uAgents**, registered on **Agentverse**, findable on **ASI:One**. ✅ done (5 agents).
- Marketplace: https://hackathons.crewbasecollective.com/marketplace (all 5 listed, see below).
- Final project must combine our work with **creations bought from 3+ different sellers** (event page also says 2+;
  plan for 3), and credit each creator. No fake trades / second accounts / buying our own work.
- **Submit by 6:00 PM** at https://hackathons.crewbasecollective.com/ : track, 3+ agent addresses, what we bought
  and from whom, repo link, 2–3 min demo video. Judging 6:00–7:30 PM (3 min per team).

## Architecture
```
User ⇄ Conversation Router → Agentic Search ⇄ Memory Store → Access Guard → Router → User
Camera/scene → Data Minimizer → Router → Memory Store → (clarifying question) → Router → User
```
- `core/` — pure-Python logic, no agent code, testable offline:
  `memory.py` (MemoryBook: long/short-term, corrections, confidence, uncertainty resolution, search tools),
  `search.py` (decomposition, 3-round agentic search loop, clarifying questions, confidence-aware answers),
  `guard.py` (role permissions, PII redaction, audit), `minimizer.py` (semantic compression + PII masking),
  `router.py` (intent classification, role prefixes like `caregiver:`, answer cache).
- `agents/` — thin uAgent wrappers, one per agent. Every agent also implements the Agent Chat Protocol
  (`shared/chat.py`) so it works standalone in ASI:One.
- `shared/models.py` — the message contract between agents. Change carefully: all agents depend on it.
- `shared/config.py` — seeds from `.env`, ports, addresses (derived from seeds), optional LLM (OpenAI-compatible;
  everything works rule-based with no key). `SHOW_STEPS=true` shows search reasoning in replies.
- All agent state lives in `ctx.storage` (`shared/runtime.py`): jobs keyed by request_id, 10-minute expiry.
  Required for hosting, because hosted agents reset module globals after every message.
  `tests/test_fresh_process.py` checks this (module reload before every handler call).
- `core/clock.py` — times are shown in `TIMEZONE` (default America/Los_Angeles; fixed `TIMEZONE_OFFSET` fallback),
  because hosted agents run on UTC. Stored times stay Unix timestamps.
- `tools/build_hosted.py` builds `hosted/<agent>/` (flat files for the Agentverse hosted editor). Lines between
  `# [local-only]` markers are left out. No circular imports allowed. Never edit `hosted/` by hand.

## Agents (addresses are public; seeds are secret)
Live = **Agentverse hosted agents** (free plan, always on, account jasimarshad@gmail.com). They passed the full demo
in Agentverse chat. Addresses are in `hosted/addresses.json`:
| Agent | Hosted address (live) | Marketplace price |
|---|---|---|
| conversation_router | agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l | 10 |
| memory_store | agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4 | 25 |
| agentic_search | agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj | 15 |
| access_guard | agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d | 10 |
| data_minimizer | agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6 | 10 |

**Retired** mailbox addresses (the local agents, ports 8001–8005, derived from the `.env` seeds). Local runs still
use them as a backup, but they're no longer the published agents. Exception: the local **router** mailbox is used
again by the demo page with `DEMO_TARGET=hosted` (the hosted workers reply to it); it's `local_router` in
`hosted/addresses.json`:
| Agent | Port | Retired mailbox address |
|---|---|---|
| conversation_router | 8001 | agent1qflna768j73vlkqmenva62n9297q5a2npwe345erjvqggx5zccwfzmhznwp |
| memory_store | 8002 | agent1qf27njpy06ug2t204404a27wkdz4ltwdtht0qfqnar555axygwrz6a2pu8h |
| agentic_search | 8003 | agent1qffgpa269s9z23xctl9hu5f8lxhrkv63agjpwv4tkq3wxs7cvpd5cflx2dq |
| access_guard | 8004 | agent1qwk5r39whx7cyk4fnalzqclk5l42jphnaf0xer50fhuwmxw0pxskxa72whd |
| data_minimizer | 8005 | agent1qg0gh2vj43xagsc2ay7eaelt26hmrs5dz3rmu2er9p9jyw2u0apekmw0y4g |

To change hosted code: edit `agents/`, `core/` or `shared/`, run `python tools/build_hosted.py --check`, then load only
the changed `hosted/<agent>/` files into Agentverse (stop the agent first). See `hosted/DEPLOY.md`.

## First thing in a new session on the laptop
The laptop copy was set up by copying files, so its git history is behind GitHub. Sync it with:
`git fetch origin && git reset --hard origin/main` (safe: `.env` and `venv/` are untracked/ignored and are kept).
After that, normal `git pull` / `git push` work.

## Running (Windows laptop: C:\Users\jasid\Documents\Memento)
- `start_agents.bat` — starts all 5 (venv, UTF-8 console). Must stay running for the local agents to respond.
  With `DEMO_TARGET=hosted` in `.env` it starts only the Router: the page then uses the 4 hosted workers
  (`config.address()` returns their hosted addresses, LOCAL_FAST maps only the router, Reset goes by `ResetMemory`
  message, images are shrunk to 320 px and sent only if `HOSTED_VISION=true`). Default `local` = unchanged.
- `setup_windows.bat` — one-time venv + deps + `.env` with random seeds (only creates `.env` if missing).
- `python demo_local.py` — whole demo in one process, no network. **Run this after any logic change.**
- `python print_addresses.py` — prints addresses from the seeds.
- `start_demo.bat` — demo web page at http://localhost:3000 (needs the agents running). Router REST `POST :8001/chat`,
  Memory Store `POST :8002/reset` (localhost only; in hosted mode the Router's `POST :8001/reset {"memory": true}`).
  `LOCAL_FAST=true` (default) = agents talk directly on 127.0.0.1.
- To apply code changes: stop the agents window (Ctrl+C or close), then double-click `start_agents.bat` again.

## Hard rules
- **Never commit `.env`** or print the seeds. Seeds = agent identity; leaking them lets others impersonate our agents.
- **Never change the seeds** — addresses would change and break the Agentverse mailboxes and marketplace listings.
- **Only one running copy** of the agents at a time (same seeds in two places = conflicts).
- Windows quirks already fixed: no `%-I` in strftime (use `%I` + lstrip), console needs `PYTHONUTF8=1`.
- Keep every agent working rule-based with no LLM key (the LLM is optional polish).

## Demo script (send to the Conversation Router)
```
My sister is Aisha
Sam said Aisha is picking me up at 5 at the Market St entrance
[scene] Jasim holds his ID card, then slips it into his back pocket; ID no longer visible
back pocket            <- answers Memento's "where did you just put your ID?"
Who's picking me up?   (ask twice: same calm words)
Where's my ID?
Actually it's 5:30
What did my sister say?
I took my pill   (twice: double-dose warning)
friend: who's picking me up?   (denied by Access Guard)
caregiver: summary
```

## Still to do (in priority order)
1. **Generic external-agent adapter in the Router**: send a ChatMessage to a bought agent's address, await the
   text reply with a timeout, fall back gracefully if it's slow/offline. Addresses configured in `.env`
   (e.g. `TTS_AGENT`, `SUMMARY_AGENT`, `SMS_AGENT`, `TRANSLATE_AGENT`). Hook points:
   - summarizer → `caregiver: summary`
   - SMS/notification → double pill log or same question 3+ times → alert caregiver
   - text-to-speech → speak Router replies
   - translation → reply in the user's language
2. Plug in the agents the team buys (3 different sellers) and **credit each seller** in README + submission.
3. `INTEGRATE.md`: copy-paste uAgent client snippet for other teams + a `json:` mode where agents reply with
   structured JSON. Link it from the marketplace listings.
4. Demo video (2–3 min) and submission before 6:00 PM.
5. ✅ Done Dec 20 2026: hosted on Agentverse (see `hosted/DEPLOY.md`). Railway/Render no longer needed.
