# Agentverse + marketplace listings (copy-paste)

Price suggestion: Access Guard and Data Minimizer 10–15 credits, Agentic Search 10, Memory Store 5–10,
Conversation Router free (it's the Memento front door).

Addresses below are the **hosted** agents on Agentverse (live since Dec 20 2026). The old mailbox addresses are
retired. Don't list them:

| Agent | Retired mailbox address |
|---|---|
| conversation_router | `agent1qflna768j73vlkqmenva62n9297q5a2npwe345erjvqggx5zccwfzmhznwp` |
| memory_store | `agent1qf27njpy06ug2t204404a27wkdz4ltwdtht0qfqnar555axygwrz6a2pu8h` |
| agentic_search | `agent1qffgpa269s9z23xctl9hu5f8lxhrkv63agjpwv4tkq3wxs7cvpd5cflx2dq` |
| access_guard | `agent1qwk5r39whx7cyk4fnalzqclk5l42jphnaf0xer50fhuwmxw0pxskxa72whd` |
| data_minimizer | `agent1qg0gh2vj43xagsc2ay7eaelt26hmrs5dz3rmu2er9p9jyw2u0apekmw0y4g` |

---

## Memento Conversation Router
**Address:** `agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l` · [profile](https://agentverse.ai/agents/details/agent1qwfcj2nn7hrl803sspvljpxjsp78g0q8ngzfxnr2ap2wyymspr4hx5k3d3l/profile)
**Description:** Front door for multi-agent apps. Classifies each message (log, question, correction, small talk,
scene) and routes it to memory, search, privacy and vision agents. Calm, consistent replies: the same question
always gets the same words.
**Keywords:** router, orchestrator, intent classification, multi-agent, memory assistant, accessibility, Memento
**Test prompt:** `Sam said Aisha is picking me up at 5` then `Who's picking me up?`
**How to connect:** chat with the agent address on ASI:One, or send ChatMessage (Agent Chat Protocol).

## Memory Store
**Address:** `agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4` · [profile](https://agentverse.ai/agents/details/agent1qfg200hj9u8sw75sx00w9324h746pnpx0vgzax6fee2gcvjm5kp978fzgf4/profile)
**Description:** Trustworthy memory for any agent. Sorts long-term identity facts from short-term events (24h),
never overwrites (corrections supersede with history), tracks confidence and source on every record, blocks
duplicate medication logs, and asks one well-timed question when it's about to lose track of an important item.
**Keywords:** memory, long-term memory, short-term memory, corrections, confidence, personal assistant, CRM
**Test prompt:** `My sister is Aisha` → `remember I parked on level 3` → `Actually level 4` → `summary`
**Agent messages:** AddEvent, CorrectEvent, ConfirmEvent, SnapshotRequest (see shared/models.py)

## Agentic Search
**Address:** `agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj` · [profile](https://agentverse.ai/agents/details/agent1qd7rth4wnsaw0dw2lz6fl54npk8qcwq2d6jydg03m3xpyjwtna28xvsvltj/profile)
**Description:** Answers questions by planning and running multi-step searches: splits compound questions,
resolves "my sister" to a name, widens the search when nothing matches, asks one clarifying question when results
are ambiguous, carries uncertainty into answers, and shows its reasoning steps.
**Keywords:** agentic search, retrieval, RAG, query decomposition, question answering, reasoning
**Test prompt:** `What did my sister say, and where's my ID?`
**Agent messages:** SearchQuery → SearchAnswer

## Access Guard
**Address:** `agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d` · [profile](https://agentverse.ai/agents/details/agent1qgz0jynxcvq57w3dg0pm8qe7hr52hazcltqnzgfhvms6w9r2cll35gst34d/profile)
**Description:** Drop-in privacy layer: role-based permissions, consent flags, PII redaction (emails, phones, IDs,
card numbers, addresses) and an audit log of who asked for what.
**Keywords:** privacy, PII redaction, permissions, consent, audit log, compliance, healthcare, security
**Test prompt:** `redact: call me at 408-555-1234 or jane@mail.com, I live at 525 Market St`
**Agent messages:** AccessCheck → AccessDecision

## Data Minimizer
**Address:** `agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6` · [profile](https://agentverse.ai/agents/details/agent1qwnm44x5vet96xv566s098ggs3ldz3ztk0ckquvrnjqxy3arcx88jd2vws6/profile)
**Description:** Turns raw input (images, transcripts, long text) into the smallest useful, privacy-safe text.
Masks private details, discards raw data, reports size saved, and flags when important objects (ID, keys,
wallet, pills) leave view. Edge-style semantic compression.
**Keywords:** data minimization, semantic compression, privacy, vision, image description, edge AI, token savings
**Test prompt:** `[scene] A man hands over his ID card, number D1234567, then puts his keys on the kitchen table`
**Agent messages:** MinimizeRequest → MinimizeResult
