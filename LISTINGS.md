# Agentverse + marketplace listings (copy-paste)

Price suggestion: Access Guard and Data Minimizer 10–15 credits, Agentic Search 10, Memory Store 5–10,
Conversation Router free (it's the Memento front door).

---

## Memento Conversation Router
**Description:** Front door for multi-agent apps. Classifies each message (log, question, correction, small talk,
scene) and routes it to memory, search, privacy and vision agents. Calm, consistent replies: the same question
always gets the same words.
**Keywords:** router, orchestrator, intent classification, multi-agent, memory assistant, accessibility, Memento
**Test prompt:** `Sam said Aisha is picking me up at 5` then `Who's picking me up?`
**How to connect:** chat with the agent address on ASI:One, or send ChatMessage (Agent Chat Protocol).

## Memory Store
**Description:** Trustworthy memory for any agent. Sorts long-term identity facts from short-term events (24h),
never overwrites (corrections supersede with history), tracks confidence and source on every record, blocks
duplicate medication logs, and asks one well-timed question when it's about to lose track of an important item.
**Keywords:** memory, long-term memory, short-term memory, corrections, confidence, personal assistant, CRM
**Test prompt:** `My sister is Aisha` → `remember I parked on level 3` → `Actually level 4` → `summary`
**Agent messages:** AddEvent, CorrectEvent, ConfirmEvent, SnapshotRequest (see shared/models.py)

## Agentic Search
**Description:** Answers questions by planning and running multi-step searches: splits compound questions,
resolves "my sister" to a name, widens the search when nothing matches, asks one clarifying question when results
are ambiguous, carries uncertainty into answers, and shows its reasoning steps.
**Keywords:** agentic search, retrieval, RAG, query decomposition, question answering, reasoning
**Test prompt:** `What did my sister say, and where's my ID?`
**Agent messages:** SearchQuery → SearchAnswer

## Access Guard
**Description:** Drop-in privacy layer: role-based permissions, consent flags, PII redaction (emails, phones, IDs,
card numbers, addresses) and an audit log of who asked for what.
**Keywords:** privacy, PII redaction, permissions, consent, audit log, compliance, healthcare, security
**Test prompt:** `redact: call me at 408-555-1234 or jane@mail.com, I live at 525 Market St`
**Agent messages:** AccessCheck → AccessDecision

## Data Minimizer
**Description:** Turns raw input (images, transcripts, long text) into the smallest useful, privacy-safe text.
Masks private details, discards raw data, reports size saved, and flags when important objects (ID, keys,
wallet, pills) leave view. Edge-style semantic compression.
**Keywords:** data minimization, semantic compression, privacy, vision, image description, edge AI, token savings
**Test prompt:** `[scene] A man hands over his ID card, number D1234567, then puts his keys on the kitchen table`
**Agent messages:** MinimizeRequest → MinimizeResult
