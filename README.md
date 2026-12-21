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

## Try it live

All 5 agents run as **hosted agents on Agentverse** (always on, nothing to install).
**Chat with the [Conversation Router](https://agentverse.ai/agents/details/agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l/profile)**: it's the front door and calls the other four
for you. Open its profile and click **Chat with Agent**, or find it on ASI:One by its address.

- **[Conversation Router](https://agentverse.ai/agents/details/agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l/profile)**: understands each message and coordinates the other agents. Start here.
  `agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l`
- **[Memory Store](https://agentverse.ai/agents/details/agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4/profile)**: remembers facts and events with corrections, confidence and double-dose checks.
  `agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4`
- **[Agentic Search](https://agentverse.ai/agents/details/agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj/profile)**: multi-step search that answers questions and shows its reasoning.
  `agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj`
- **[Access Guard](https://agentverse.ai/agents/details/agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d/profile)**: role permissions, consent, PII redaction and an audit log.
  `agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d`
- **[Data Minimizer](https://agentverse.ai/agents/details/agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6/profile)**: turns scenes and long text into small, privacy-safe notes.
  `agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6`

Try, in order: `My sister is Aisha` → `Sam said Aisha is picking me up at 5` → `What did my sister say?` →
`friend: who's picking me up?` → `caregiver: summary` → `Someone called from 408-555-0199 saying my bank account
is locked` → `What's my day look like?`

Hosted vs local: the hosted agents are rule-based unless an LLM key is added as an Agentverse secret. The demo
web page (camera, Behind-the-scenes panel) runs on a laptop, but it can use the hosted agents (see
[Demo page on the hosted agents](#demo-page-on-the-hosted-agents)). How the hosted bundles are built and deployed:
[`hosted/DEPLOY.md`](hosted/DEPLOY.md). The original mailbox agents (run from a laptop) are retired as published
agents; their addresses are listed in `hosted/DEPLOY.md`.

## Run locally (on your laptop)

The local version is a full backup of the hosted one and adds the demo web page. It uses its own agent
addresses (derived from the seeds in your `.env`), so it doesn't clash with the hosted agents.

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

## Demo UI (laptop, http://localhost:3000)

A calm, phone-sized chat for the person using Memento, plus a "Behind the scenes" panel for the judges.
It talks to the **live** agents: every message goes Router → Agentic Search → Memory Store → Access Guard (…) as real
uAgent messages.

```
start_agents.bat     # 1) the 5 agents (keep this window open)
start_demo.bat       # 2) the page server on port 3000; opens the browser   (or: python demo/server.py)
```

- **Chat:** type, or tap 🎤 (Chrome speech recognition, en-US). Memento's clarifying questions show up as yellow bubbles.
  Your next message answers them.
- **Viewing as User / Caregiver / Friend:** sends `caregiver: …` / `friend: …` so you can show the Access Guard
  denying a friend.
- **Behind the scenes:** shows the agent path lighting up in order and Agentic Search's reasoning steps. The
  "Behind the scenes" button hides it.
- **Data Minimizer at work** (top of the panel; **Show minimizer** makes it a large overlay for the stage) plays
  once for each frame sent, using only the minimizer's real response:
  1. the raw frame with its real JPEG size
  2. a scan line while the agents describe it (gives up after 20 s)
  3. the frame pixelates away
  4. the caption is typed out, then the structured JSON, with watch-list events highlighted ("ID → out of view")
  5. a size counter runs from raw to stored bytes, with only the badges the report supports
  6. the image is removed from the page and its blob URL revoked
  
  A text scene starts at step 4 ("Scene described in text"). With reduced motion on, it shows the result directly.
  The last 3 results stay as text-only rows.
- **📷 Watch mode:** the camera button starts and stops a live preview, with a red "● Watching" dot and a timer.
  - Every 3 s the page grabs a frame (≤512 px JPEG, q 0.6). It sends the frame only if the scene changed: the mean
    pixel difference on a 32×32 grayscale copy must be ≥ 6. Tune this with `/?diff=4`.
  - Only one frame is in flight at a time. The Data Minimizer asks the vision model for strict JSON at
    temperature 0: `{"caption", "objects", "watch_items": [{"item": "ID|keys|wallet|phone|pills|glasses",
    "state": "in_hand|visible|put_away|out_of_view", "location"}]}`.
  - The Router tracks `watch_items` across frames. An item that was visible and is now out of view with no
    location makes Memory Store ask "Quick check: where did you just put your ID?" (rate-limited). The question is
    a yellow bubble and is spoken aloud. If the model saw where it went ("table"), Memento stores the location
    instead. Camera frames never count as the answer to a question.
  - Frames get no chat bubbles. The panel log adds a row only when the caption changes; repeats show as "no change
    ×N". The "In view" chips come from `watch_items`. Totals show frames seen / sent / no change, raw → stored,
    and images kept: 0.
  - Watching stops after 3 minutes or when the tab is hidden. "Snap one photo" sends a single frame to the chat.
  - **Real vision model only.** Set `VISION_MODEL=gpt-4o-mini` plus a key, then restart the agents and the demo
    server. The key is `VISION_API_KEY`, which keeps the text LLM off, or `LLM_API_KEY`. An `sk-…` key goes to
    OpenAI for vision automatically. Without a key nothing is sent: the panel says "Vision model not configured:
    frames are not being described", and a prefilled text box lets you narrate the scene.
- **Demo script** drawer: one click per demo line, in case the mic fails on stage. **↺ Start fresh** clears
  Memento's memory before a run.

How it works:
- The Conversation Router exposes `POST http://127.0.0.1:8001/chat` with `{text, role, image}` → `{reply, question,
  trace, steps, report, ...}`, using uAgents `on_rest_post`. It runs the same routing as the chat protocol and collects
  the agents' replies for that request. Memory Store has a `POST /reset`. uAgents only accepts REST calls from this
  machine, so nobody on Agentverse can reach either endpoint.
- `demo/server.py` (FastAPI) serves `demo/index.html` and forwards `/api/chat`, `/api/scene` and `/api/reset` to
  those endpoints, so the browser never needs CORS.
- **Local fast path** (`LOCAL_FAST=true`, the default): when all 5 agents run on the same machine, they deliver to
  each other directly on `127.0.0.1` instead of through the Agentverse mailbox. A question drops from ~14 s to ~0.1 s.
  Messages from ASI:One users and other teams' agents still use the mailbox as before.

### Demo page on the hosted agents

The page needs the Router's REST endpoints, which hosted agents can't serve, so the **Router always runs on the
laptop**. With `DEMO_TARGET=hosted` in `.env`, Memory Store, Agentic Search, Access Guard and Data Minimizer are the
**hosted** agents on Agentverse:

```
DEMO_TARGET=hosted      # in .env (default: local = all 5 agents on this laptop)
start_agents.bat        # now starts only the Conversation Router
start_demo.bat          # same page, same URL
```

- The hosted agents reply to the laptop's Router through its **Agentverse mailbox**, so the Router must be connected to
  its mailbox (address `agent1qflna768j73vlkqmenva62n9297q5a2npwe345erjvqggx5zccwfzmhznwp`). Replies take a few seconds longer.
- **Reset demo** sends a `ResetMemory` message from the Router to the hosted Memory Store. It accepts it only from
  the hosted Router or this laptop's Router (`local_router` in `hosted/addresses.json`).
- **Shared memory:** the hosted Memory Store has one memory, so the page and people chatting with the hosted Router
  see the same notes, and Reset clears it for everyone.
- **Camera:** frames are shrunk to 320 px (Agentverse limits message size). The hosted Data Minimizer can only describe
  images if a vision key is added as an Agentverse secret (`VISION_API_KEY`, `VISION_MODEL`); then set
  `HOSTED_VISION=true` in `.env`. Until then the page doesn't send images and asks you to describe the scene in text.
- Back to the all-local setup: remove the line (or set `DEMO_TARGET=local`) and restart `start_agents.bat`.

### Watch demo: phone, wallet, license (multi-hop memory)
1. Say "My license is in my wallet" (a long-term fact; optional safety seed).
2. Show your phone, then put it out of view. Memento asks "Quick check: where did you just put your phone?" Answer: "left pocket".
3. Show your wallet, open it to show the license, close it, put it away. Memento asks about the wallet. Answer: "back pocket".
4. Ask "Where's my license?" → *"Your license is in your wallet, and your wallet is in your back pocket (you put it there at 4:31 PM)."*
   The search steps show each hop: synonym resolution (license = driver's license = ID card = ID), item → container → location (max 3 hops).
   Low-confidence hops are said with "I think" / "I'm not completely sure".

How it stays reliable:
- **Per-item cooldown**: `CLARIFY_COOLDOWN_SECONDS` in `.env` (default 900; set to 0 for the live demo). Each item is tracked separately.
- **One question at a time**: if two items go missing together, the Router queues the second question and asks it after the first answer.
- **Two-frame check**: an item that simply stops being listed must be missing in 2 frames in a row before Memento asks;
  the page sends the next frame right away (`recheck`), even if it looks similar.
- **Containment**: a card seen going into a wallet (vision `containment`, or a card that vanishes while the wallet is in view)
  is stored as "ID inside wallet", not as a lost item. The wallet's location stays a short-term event.
- Each step has a narrated `[scene]` fallback button in the Demo script drawer, in case the camera misses something.
## Optional LLM

Everything works rule-based with no key. Set `LLM_API_KEY` in `.env` (ASI:One key from asi1.ai, or OpenAI with
`LLM_BASE_URL=https://api.openai.com/v1`) for nicer phrasing, LLM-based corrections and query decomposition.
For real images set `VISION_MODEL` (e.g. `gpt-4o-mini` with OpenAI).

**Natural-language understanding** (`core/understand.py`): with a key, three small parsers ask the LLM for strict JSON
(temperature 0, 6 s timeout) and fall back to the rule-based parsers otherwise:
1. **Clarify answers**: "My friend bob has it" → with Bob; "I gave it to my sister" → with Aisha (from identity);
   "back pocket" → in your back pocket. The raw sentence is never stored as the location.
2. **Logs that move an item**: "Bob put my phone on the table", "I left my keys in the car", "Aisha took my wallet"
   → an object-location event that supersedes the old place (history kept, who moved it recorded).
3. **Question understanding**: "where is the thing I attend calls with" → phone, "my cards" → wallet,
   "my license" → ID → containment chain. Shown as the first search step ("Understood '…' as: phone").
   Answers use the latest place and mention the previous one: *"Bob put your phone on the table at 4:36 PM.
   Before that, Bob had it."*
4. **Intent first**: every message is classified (LLM one word at temperature 0, then a regex that also knows
   "wheres", "whats", "whos", "do you know where"). Only a non-question counts as the answer to a pending question.
   The Router keeps one pending-question slot per user (item + question id); the page sends the id back with the answer.
5. **Reverse lookup**: "What's on the table?" / "What do I have in my pocket?" lists every item whose latest place
   matches (fuzzy: "table" matches "on the kitchen table"), with times, and what's inside it.

An OpenAI key in `LLM_API_KEY` with the ASI:One URL is used for vision and these parsers (`PARSE_MODEL`, default
`gpt-4o-mini`); other text features stay rule-based. `PARSE_LLM=false` turns the parsers off.

## Plugging in marketplace buys

- Text-to-speech / speech-to-text → wrap the Router's replies / inputs
- Summarizer → in `core/memory.py` `daily_summary()`
- SMS / notification sender → send the caregiver a message from the Router when Memory flags a double pill
  or a repeated question
Credit each creator in the submission.

## Built with

Memento combines our 5 agents with 3 agents bought from other builders on the AgentVerse Winterhack marketplace.
Each one is called through the Router's external-agent adapter (Agent Chat Protocol, 15 s timeout); if it is slow
or offline, Memento falls back to its own answer, so the demo never breaks.

| Agent | Seller | What it does in Memento |
|---|---|---|
| **Scam Sender Checker** (`agent1qdsh5a4f4s4t2ttfjymvnmpt6xk7p5e7s280c43sarw697k7h8xmcucrt0u`) | siddharthhtyagi | When the user describes a call, text or email with a number, address or website ("Someone called from 408-555-0199 saying my bank account is locked"), Memento sends "<claimed sender>: <number>" to it. On HIGH RISK / SUSPICIOUS it tells the user calmly not to call back or share anything and logs a caregiver alert. |
| **AgentDoc** (`agent1qtagadpgv47gv7cvawcfx32tws22q9z90a4crqjjv6c79atdynq8gz9jy6q`) | hyunhomon | "caregiver: summary": today's memory log, already redacted by Access Guard, is summarized by AgentDoc for the caregiver. |
| **DEADLINEDESK** (`agent1qtkxa4tacsyxeg0mr9esarwrkxr7hkytafsegfn2cy4rk7gh3yavz4za0qa`) | | "What's my day look like?" / "What's next today?": today's appointments and pickups are turned into a simple timeline. |

Addresses are set in `.env` (`SCAM_AGENT`, `SUMMARY_AGENT`, `TIMELINE_AGENT`). The demo page shows them in
Behind the scenes under "From other builders", with a "bought" tag.

## Privacy

Raw audio/images are never stored — only minimized text. Short-term memories expire after 24h.
Every answer passes through Access Guard and is audit-logged. Corrections never overwrite history.
