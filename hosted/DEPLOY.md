# Deploying Memento as Agentverse HOSTED agents

## Live now (deployed Dec 20 2026, free plan)

| Agent | Hosted address | Profile |
|---|---|---|
| conversation_router (chat with this one) | `agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l` | [profile](https://agentverse.ai/agents/details/agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l/profile) |
| memory_store | `agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4` | [profile](https://agentverse.ai/agents/details/agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4/profile) |
| agentic_search | `agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj` | [profile](https://agentverse.ai/agents/details/agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj/profile) |
| access_guard | `agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d` | [profile](https://agentverse.ai/agents/details/agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d/profile) |
| data_minimizer | `agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6` | [profile](https://agentverse.ai/agents/details/agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6/profile) |

**Retired** mailbox addresses. These were the local agents that ran from the laptop. Local runs still use them as a
backup, but they're no longer the published agents:
`agent1qflna768j73vlkqmenva62n9297q5a2npwe345erjvqggx5zccwfzmhznwp` (router),
`agent1qf27njpy06ug2t204404a27wkdz4ltwdtht0qfqnar555axygwrz6a2pu8h` (memory),
`agent1qffgpa269s9z23xctl9hu5f8lxhrkv63agjpwv4tkq3wxs7cvpd5cflx2dq` (search),
`agent1qwk5r39whx7cyk4fnalzqclk5l42jphnaf0xer50fhuwmxw0pxskxa72whd` (guard),
`agent1qg0gh2vj43xagsc2ay7eaelt26hmrs5dz3rmu2er9p9jyw2u0apekmw0y4g` (minimizer).

**Demo page (`DEMO_TARGET=hosted`):** the laptop's Router mailbox (the retired router address above) is back in use. The hosted
Memory Store trusts it as `local_router` in `hosted/addresses.json` (clarify questions on the ack, and `ResetMemory`).
Keep it connected to its Agentverse mailbox. It's one of the 8 free-plan agents.

## Updating a live agent

1. Change `agents/`, `core/` or `shared/` (never `hosted/` directly), then run `python tools/build_hosted.py --check`.
2. Commit and push, then list the changed bundle files: `git diff --stat <last deployed commit> -- hosted/`.
3. For each affected agent in Agentverse: **Stop** it, replace only the changed files, **Save**, **Start**, then check **Logs**
   (`[config] time zone: …` should appear with no errors).
4. Test in the Router's chat.

## Gotchas (learned during the first deploy)

- **No circular imports.** Agentverse rejects an agent whose files import each other in a loop (error 15005). That's
  why `core/vocab.py` exists (it broke a `memory` ⇄ `understand` loop). `build_hosted.py` now fails on any cycle.
- **Stop the agent before editing its code.** Edits to a running hosted agent don't apply reliably. Stop, edit, save, start.
- **The free plan allows 8 agents** in total. Memento uses 5, so there's room for only 3 more (test copies count).
- **Replies to timed-out calls must go to the user's chat session.** The Router's timeout check (on_interval) runs in
  a new session, and Agentverse chat drops a reply sent from it. `ext_start` saves the chat session in the job and
  `ext_finish` restores it (`ctx._session`) before replying.
- **raw.githubusercontent.com caches files** for several minutes. When loading files from GitHub, use a commit SHA in
  the URL (`https://raw.githubusercontent.com/<owner>/<repo>/<sha>/hosted/...`), not `main`, or you may get the old version.
- **Hosted agents run on UTC.** Times are shown in `TIMEZONE` (default America/Los_Angeles). If zoneinfo isn't available
  there, `TIMEZONE_OFFSET` (default -8, no daylight saving) is used. The Logs show which one is in use.
- **Bought agents time out after 5 s when hosted** (15 s locally). Set `EXTERNAL_TIMEOUT` as a secret to change it.

Hosted agents run on Agentverse. They're free, always on, and need no laptop. The local version
(`start_agents.bat`) keeps working as a backup. **Run only one of them at a time for live demos.** The two sets
have different addresses, so they won't conflict, but users should talk to one Router.

## First-time deploy (how it was done)

Why this guide is manual: `avctl` isn't installed and `AGENTVERSE_API_KEY` isn't set, so it can't deploy
automatically. If you set both up later, the same files can be pushed with `avctl hosting deploy`.

## What's in `hosted/`

| Folder | Files to paste into Agentverse |
|---|---|
| `memory_store/` | agent.py, memento_addresses.py, memento_chat.py, memento_clock.py, memento_config.py, memento_memory.py, memento_models.py, memento_router.py, memento_runtime.py, memento_understand.py, memento_vocab.py |
| `agentic_search/` | agent.py, memento_addresses.py, memento_chat.py, memento_clock.py, memento_config.py, memento_memory.py, memento_models.py, memento_runtime.py, memento_search.py, memento_understand.py, memento_vocab.py |
| `access_guard/` | agent.py, memento_addresses.py, memento_chat.py, memento_clock.py, memento_config.py, memento_guard.py, memento_models.py, memento_runtime.py |
| `data_minimizer/` | agent.py, memento_addresses.py, memento_chat.py, memento_clock.py, memento_config.py, memento_guard.py, memento_minimizer.py, memento_models.py, memento_runtime.py |
| `conversation_router/` | agent.py, memento_addresses.py, memento_chat.py, memento_clock.py, memento_config.py, memento_guard.py, memento_memory.py, memento_models.py, memento_router.py, memento_runtime.py, memento_search.py, memento_understand.py, memento_vocab.py |

These files are **generated**. Never edit them in Agentverse or in `hosted/`. Change `agents/`, `core/` or `shared/`, then run
`python tools/build_hosted.py --check` and paste again.

## Step 1: Create the 5 empty hosted agents (to get their addresses)

Each agent needs the others' addresses, so create all five first.

1. Go to https://agentverse.ai, sign in (the account you used for the mailbox agents) and click **Agents** in the left menu.
2. Click **+ Launch an Agent** (or **+ New Agent**), then choose **Blank Agent**. If you're asked about a template, pick the empty one.
3. Name it exactly `memento_memory_store`. Click **Create**.
4. On the agent page, copy its address (the `agent1q…` under the name).
5. Repeat steps 2–4 for `memento_agentic_search`, `memento_access_guard`, `memento_data_minimizer` and
   `memento_conversation_router`.

## Step 2: Put the addresses in the bundles

1. Open `hosted/addresses.json` and paste each address into `"agents"`. The `"bought"` addresses are already filled in.
2. Run:
   ```
   venv\Scripts\python tools\build_hosted.py --check
   ```
   All 5 must say `OK`, and the "no hosted address yet" note must be gone.

## Step 3: Paste the code (in this order)

Order: **memory_store → agentic_search → access_guard → data_minimizer → conversation_router**.

For each agent:

1. Open the agent in Agentverse and click the **Build** tab (the code editor).
2. Open `agent.py` in the editor and replace its whole content with `hosted/<agent>/agent.py` (open the file in
   Notepad, press Ctrl+A, Ctrl+C, then paste into the editor with Ctrl+A, Ctrl+V).
3. For every other file in that folder: click **+ New File**, type the exact file name (for example
   `memento_config.py`), and paste its content. File names must match exactly. Imports depend on them.
4. Click **Save**, then **Start** (or **Run**). Open the **Logs** tab. You should see the agent start with no
   `ModuleNotFoundError`.
5. **Overview** tab: fill in the description/README (you can copy them from the mailbox agents) and keep
   "Agent Chat Protocol" visible, so the agent shows up as ASI Available.

## Step 4 (optional): The LLM / vision key, as secrets

Everything works rule-based without any key. To turn on the LLM parsers and camera vision on the hosted agents,
open the agent, then **Agent Settings** (or **Secrets / Environment variables**), and add the same
variables as in your local `.env`. Never paste the key into code.

| Agent | Variables |
|---|---|
| conversation_router | `LLM_API_KEY`, `LLM_BASE_URL`, `PARSE_MODEL` (intent classification) |
| memory_store | `LLM_API_KEY`, `LLM_BASE_URL`, `PARSE_MODEL` (move / answer parsing) |
| agentic_search | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `PARSE_MODEL` (query understanding) |
| data_minimizer | `VISION_API_KEY`, `VISION_BASE_URL`, `VISION_MODEL` (describe images) |
| access_guard | none |
| any (optional) | `TIMEZONE` (default America/Los_Angeles), `TIMEZONE_OFFSET` (fallback, default -8), `EXTERNAL_TIMEOUT` (router, default 5) |

Restart the agent after adding secrets.

## Step 5: Test

Standalone, in each agent's **Chat** (or ASI:One, by address):

- Memory Store: `My sister is Aisha`, then `remember I parked on level 3`, then `Actually level 4`, then `summary`
- Agentic Search: `What did my sister say, and where's my ID?`
- Access Guard: `redact: call me at 408-555-1234 or jane@mail.com, I live at 525 Market St`
- Data Minimizer: `[scene] A man hands over his ID card, number D1234567, then puts his keys on the kitchen table`

Full demo, through the hosted **Conversation Router**:
```
My sister is Aisha
Sam said Aisha is picking me up at 5
What did my sister say?
friend: who's picking me up?
caregiver: summary
Someone called from 408-555-0199 saying my bank account is locked
What's my day look like?
```

## What's different when hosted

- **Off unless you add secrets:** LLM parsing (rules are used instead) and image description in the Data Minimizer
  (text scenes still work).
- **Local only:** the demo web page bridge (`POST :8001/chat`, `POST :8002/reset`), the Behind-the-scenes panel and
  `external_replies.log`. The web page talks to the local agents.
- **State:** all memory lives in each agent's Agentverse storage, which persists between messages and restarts.
  Pending work expires after 10 minutes.
- **Bought agents:** calls to Scam Sender Checker / AgentDoc / DEADLINEDESK have a timeout of `EXTERNAL_TIMEOUT`
  (5 s hosted, 15 s locally), checked by a 2-second interval on the Router. If one doesn't answer, Memento replies with its own answer.
