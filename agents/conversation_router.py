"""Conversation Router agent: the front door. Talk to this one in ASI:One.
It classifies each message and coordinates Memory Store, Agentic Search, Access Guard and Data Minimizer.
Locally it also exposes POST /chat on port 8001 for the demo web page (demo/server.py).

All state lives in ctx.storage (see shared/runtime.py), so the agent also works on Agentverse hosting, where
module globals are reset after every message. Lines between [local-only] markers are left out of the hosted
bundle by tools/build_hosted.py."""
# [local-only]
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
# [/local-only]
import json
import os
import re
import time
from uuid import UUID, uuid4

from uagents import Agent, Context, Model

from core.clock import day as clock_day, local as clock_local
from core.guard import data_type_of
from core.memory import TIME_RE, MemoryBook, canon_item, hhmm, item_label
from core.router import SMALLTALK, AnswerCache, classify, split_role
from core.search import second_person
from shared import config
from shared.chat import chat_protocol, make_reply
from shared.models import (AccessCheck, AccessDecision, AddEvent, ClarifyRequest, ConfirmEvent, CorrectEvent,
                           EventAck, MinimizeRequest, MinimizeResult, ResetDone, ResetMemory, SearchAnswer,
                           SearchQuery, Snapshot, SnapshotRequest)
from shared.runtime import job_get, job_new, job_pop, job_update, jobs_load, jobs_save, offthread, sget, sset

# [local-only]
agent = Agent(name="conversation_router", seed=config.seed("router"), port=config.port("router"), mailbox=True,
              resolve=config.resolver())
# [/local-only]
MEMORY, SEARCH, GUARD, MINIMIZER = (config.address(n) for n in ("memory", "search", "guard", "minimizer"))
NAMES = {MEMORY: "Memory Store", SEARCH: "Agentic Search", GUARD: "Access Guard", MINIMIZER: "Data Minimizer"}
LLM = config.llm if config.LLM_API_KEY else None
INTENT_LLM = config.parse_llm if config.PARSE_KEY else LLM  # one-word intent, temperature 0; rules as fallback
NOT_ANSWERS = {"question", "scene", "admin", "smalltalk"}  # these never count as an answer to a pending question

# Storage keys: "jobs" (request_id -> pending work), "clarify" (user -> the ONE pending question {item, qid,
# question}), "clarify_queue" (user -> [[item, question]]), "last_user", "cache" (answer cache), "ext"
# (bought agent address -> [request_id] waiting for its reply), "demo" (demo page request + trace), "watch".

# ---------- Demo web page (local REST bridge) ----------
DEMO_USER = "demo-user"   # fixed id for the local web page (not a real agent address)
DEMO_TIMEOUT = 25 if config.DEMO_TARGET == "local" else 45  # hosted workers reply through the Router's mailbox


def demo_get(ctx) -> dict:
    return sget(ctx, "demo", {}) or {}


def demo_edit(ctx, fn, did: str = None):
    """Change the current demo record (only while a demo request is running, and only that request's)."""
    d = demo_get(ctx)
    if d.get("id") and (did is None or d["id"] == did):
        fn(d)
        sset(ctx, "demo", d)


def jdid(job: dict) -> str:
    """The demo request a job belongs to; a job from a finished/timed-out request matches nothing."""
    return job.get("demo") or "none"


def hop(ctx, agent_name: str, detail: str = "", **extra):
    """One step in the Behind-the-scenes trace. Returns its index (or None when no demo request is running)."""
    d = demo_get(ctx)
    if not d.get("id"):
        return None
    d["trace"].append(dict(agent=agent_name, detail=detail, **extra))
    sset(ctx, "demo", d)
    return len(d["trace"]) - 1


def new_job(ctx, **kw) -> str:
    if kw.get("user") == DEMO_USER:
        kw["demo"] = demo_get(ctx).get("id")
    return job_new(ctx, **kw)


async def send(ctx: Context, to: str, msg: Model, user: str = None, detail: str = ""):
    if user == DEMO_USER:
        hop(ctx, NAMES.get(to, to), detail)
    await ctx.send(to, msg)


async def reply(ctx: Context, user: str, text: str, end: bool = True, did: str = None):
    if user == DEMO_USER:
        demo_edit(ctx, lambda d: d["replies"].append(text), did)
        return
    await ctx.send(user, make_reply(text, end=end))


# ---------- answer cache (same question -> same calm words), in storage ----------
def cache_get(ctx, q: str):
    return (sget(ctx, "cache", {}) or {}).get(AnswerCache.key(q))


def cache_put(ctx, q: str, a: str):
    c = sget(ctx, "cache", {}) or {}
    c[AnswerCache.key(q)] = a
    sset(ctx, "cache", c)


def cache_clear(ctx):
    sset(ctx, "cache", {})


# ---------- Agents bought from other builders (generic external-agent adapter) ----------
# A call is a stored job: we send a ChatMessage, and the job is finished either by the agent's text reply
# (it arrives through the chat protocol) or by the timeout check (on_interval), which falls back to our own
# answer. No asyncio futures, so it works when every message runs in a fresh process.
EXT = config.BOUGHT
BOUGHT_ADDRS = {b["address"]: b["name"] for b in EXT.values() if b["address"]}


def ext_log(addr: str, text: str):
    """Local only: what bought agents said goes to external_replies.log (gitignored)."""
    if config.HOSTED or os.getenv("EXT_LOG", "on") == "off":
        return
    try:
        import pathlib as _p
        with (_p.Path(__file__).resolve().parent.parent / "external_replies.log").open("a", encoding="utf-8") as f:
            f.write(f"{clock_local().strftime('%H:%M:%S')} {BOUGHT_ADDRS.get(addr, addr)}: {text[:600]!r}\n")
    except (OSError, NameError):
        pass


def agentdoc_text(raw: str) -> str:
    """AgentDoc replies with JSON {"result": {"summary": [{"text": ...}]}}: turn it into bullet points."""
    try:
        d = json.loads(raw)
        items = [x.get("text", "").strip() for x in (d.get("result") or {}).get("summary", []) if isinstance(x, dict)]
        items = [i for i in items if i]
        return "\n".join(f"• {i}" for i in items) if items else ""
    except (ValueError, AttributeError):
        return raw.strip()


async def ext_start(ctx: Context, key: str, text: str, user: str, detail: str, fallback: str, **extra) -> bool:
    """Ask a bought agent. Returns False if it isn't configured (the caller answers on its own)."""
    addr = EXT[key]["address"]
    if not addr:
        return False
    ti = hop(ctx, EXT[key]["name"], detail, bought=True, status="working") if user == DEMO_USER else None
    rid = new_job(ctx, user=user, ext=key, fallback=fallback, deadline=time.time() + config.EXTERNAL_TIMEOUT,
                  trace_i=ti, session=str(getattr(ctx, "session", "") or ""), **extra)
    pend = sget(ctx, "ext", {}) or {}
    pend.setdefault(addr, []).append(rid)
    sset(ctx, "ext", pend)
    ext_log(addr, ">> " + text)
    try:
        await ctx.send(addr, make_reply(text, end=False))
    except Exception as e:  # unreachable: answer with our own right away
        ctx.logger.warning(f"[external] {EXT[key]['name']}: {e}")
        job = job_pop(ctx, rid)
        if job:
            await ext_finish(ctx, job, None)
    return True


async def ext_reply(ctx: Context, addr: str, text: str):
    """A bought agent answered: finish the oldest call still waiting for it (late or extra messages are ignored)."""
    pend = sget(ctx, "ext", {}) or {}
    rids, jobs, rid = pend.get(addr, []), jobs_load(ctx), None
    while rids:
        r = rids.pop(0)
        if r in jobs:
            rid = r
            break
    sset(ctx, "ext", pend)
    job = job_pop(ctx, rid) if rid else None
    if job:
        await ext_finish(ctx, job, text)


async def ext_finish(ctx: Context, job: dict, text):
    """Turn a bought agent's reply (or None = timed out) into Memento's answer, and update the trace."""
    if job.get("session"):  # the timeout check runs in a fresh session; chat UIs (Agentverse) only accept
        ctx._session = UUID(job["session"])  # replies in the user's own session, so reply in that one
    key, status = job["ext"], "done"
    if key == "scam":
        if text is None:
            out, status, detail = job["fallback"], "timeout", "no answer in time → fell back to our own"
        else:
            short = text.strip().splitlines()[0][:90] if text.strip() else "(empty)"
            detail = f"verdict: {short}"
            if RISKY.search(text) and not SAFE.search(text):
                rid = new_job(ctx, user=job["user"], silent=True)
                await send(ctx, MEMORY, AddEvent(request_id=rid, source="system",
                                                 text=f"Caregiver alert: possible scam from {job['contact']} "
                                                      f"(claimed to be {job['claimed']}). Scam Sender Checker: {short}"),
                           job["user"], "log a caregiver alert")
                out = "That looks like a scam. Don't call back or share anything. I've let your caregiver know."
            else:
                out = ("The scam checker didn't flag that one, so it looks OK. Still, be careful: never share "
                       "passwords, codes or bank details on the phone.")
    elif key == "summary":
        s = agentdoc_text(text) if text else ""
        out = f"{s}\n\n(Summary by AgentDoc)" if s else job["fallback"]
        status, detail = ("done", "summary ready") if s else ("timeout", "no answer in time → fell back to our own")
    else:  # timeline
        out = f"{text.strip()}\n\n(Timeline by DEADLINEDESK)" if text and text.strip() else job["fallback"]
        status, detail = ("done", "timeline ready") if text and text.strip() else \
            ("timeout", "no answer in time → fell back to our own")
    if job.get("trace_i") is not None:
        demo_edit(ctx, lambda d: d["trace"][job["trace_i"]].update(status=status, detail=detail), jdid(job))
    await reply(ctx, job["user"], out, did=jdid(job))


CONTACT_RE = re.compile(r"(\+?\d[\d\s().-]{6,}\d)|([\w.+-]+@[\w-]+\.[\w.]+)|"
                        r"\b((?:[a-z0-9-]+\.)+(?:com|net|org|io|co|info|biz|xyz|us|top|app|online|site|me))\b", re.I)
# Scam context: a typical scam word, or a call/text/email from someone the user doesn't know.
# ("Dr. Lee said call 408-555-1234 to reschedule" is a note to remember, not a scam report.)
SCAM_WORDS = re.compile(r"\b(bank|account|locked|prize|won|winner|refund|irs|gift ?cards?|verify|verification|"
                        r"suspended|password|pin|urgent|lottery|warrant|social security|crypto|bitcoin)\b", re.I)
CONTACT_VERBS = re.compile(r"\b(call(?:ed|ing|s)?|text(?:ed|s)?|e-?mail(?:ed|s)?|messag(?:ed|es)|says?|saying)\b", re.I)
UNKNOWN_SENDER = re.compile(r"\b(someone|somebody|some (?:guy|man|woman|person)|a stranger|an? unknown|"
                            r"a number|a man|a woman|a guy|they)\b", re.I)
RISKY = re.compile(r"high[\s_-]*risk|suspicious|scam|fraud", re.I)
SAFE = re.compile(r"\b(not (?:a )?(?:scam|suspicious)|low[\s_-]*risk|safe)\b", re.I)
SCAM_FALLBACK = ("I couldn't check that number right now. To be safe, don't call back or share anything "
                 "until your caregiver has had a look.")
DAY_RE = re.compile(r"\b(my day|what'?s next|whats next|today'?s (?:plan|plans|schedule|appointments)|"
                    r"what do i have (?:on |planned |going on )?today|plans? (?:for )?today|schedule (?:for )?today|"
                    r"what(?:'s| is) (?:happening|on) today)\b", re.I)


def scam_signal(msg: str):
    """'Someone called from 408-555-0199 saying my bank account is locked' -> ('Bank', '408-555-0199')."""
    m = CONTACT_RE.search(msg)
    if not m or not (SCAM_WORDS.search(msg) or (CONTACT_VERBS.search(msg) and UNKNOWN_SENDER.search(msg))):
        return None
    contact = next(g for g in m.groups() if g).strip(" .,")
    if m.group(1) and sum(c.isdigit() for c in contact) < 7:
        return None  # a time or a small number, not a phone number
    c = re.search(r"\b(?:from|claiming to be|pretending to be|says? (?:it'?s|they(?:'re| are)))\s+(?:the |my |a )?"
                  r"([A-Za-z][A-Za-z&]+(?:\s[A-Z][A-Za-z&]+)*)", msg)
    if c and c.group(1).lower() not in ("someone", "somebody", "a", "an", "number", "unknown"):
        claimed = c.group(1).strip()
    else:
        low = msg.lower()
        claimed = next((name for w, name in [("bank", "Bank"), ("irs", "IRS"), ("prize", "Prize notice"),
                                             ("amazon", "Amazon"), ("police", "Police"), ("medicare", "Medicare")]
                        if w in low), "Unknown sender")
    return claimed, contact


# ---------- Watch mode (continuous camera on the demo page) ----------
# Which watch-list items were in view in the previous frames, so an item that disappears ("ID went into the
# pocket") is noticed even if one frame's description doesn't say so.
CARD_ITEMS = {"ID"}          # small flat things that vanish into a wallet
CARD_HOLDERS = {"wallet"}
WATCH_EMPTY = {"session": None, "frame": 0, "seen": {}, "missing": {}, "prev_visible": []}


def item_name(o: str) -> str:
    """Canonical display name: 'driver's license' / 'id card' -> 'ID', 'pill bottle' -> 'pills'."""
    return item_label(canon_item(o))


def watch_track(ctx, session: str, structured: dict, already: set) -> list:
    """Compare this frame's watch_items (from the vision model) with what was in view before.
    - explicitly put away / out of view: with a location -> 'placed', without -> 'left_view' (Memento asks)
    - just not listed any more: must be missing in 2 frames in a row (one missed frame is not enough)
    - a card that disappears while the wallet is in view went into the wallet (no question)"""
    watch = sget(ctx, "watch", None) or dict(WATCH_EMPTY)
    if watch["session"] != session:
        watch = dict(WATCH_EMPTY, session=session, seen={}, missing={}, prev_visible=[])
    watch["frame"] += 1
    items = structured.get("watch_items")
    if items is None:  # no strict-JSON vision reply: nothing reliable to track
        sset(ctx, "watch", watch)
        return []
    now = {item_name(wi["item"]): wi for wi in items}
    visible = {i for i, wi in now.items() if wi.get("state") in ("in_hand", "visible")}
    holders_in_view = (visible | set(watch["prev_visible"])) & CARD_HOLDERS
    gone = []
    for item in list(watch["seen"]):
        if item in visible:
            watch["missing"].pop(item, None)
            continue
        wi = now.get(item) or {}
        explicit = wi.get("state") in ("put_away", "out_of_view")
        if not explicit:
            watch["missing"][item] = watch["missing"].get(item, 0) + 1
            if watch["missing"][item] < 2:
                continue  # wait for one more frame before deciding
        del watch["seen"][item]
        watch["missing"].pop(item, None)
        if item in already:
            continue
        if wi.get("location"):
            gone.append({"item": item, "status": "placed", "location": wi["location"]})
        elif item in CARD_ITEMS and holders_in_view:
            holder = sorted(holders_in_view)[0]
            gone.append({"item": item, "status": "inside", "location": holder})
        else:
            gone.append({"item": item, "status": "left_view", "location": None})
    for i in visible:
        watch["seen"][i] = now[i]["state"]
    watch["prev_visible"] = sorted(visible)
    sset(ctx, "watch", watch)
    return gone


# ---------- the conversation ----------
async def on_chat(ctx: Context, sender: str, text: str, answer_to: str = None):
    # A reply from a bought agent: it finishes the call waiting for it, it is never treated as a user
    if sender in BOUGHT_ADDRS:
        ext_log(sender, text)
        await ext_reply(ctx, sender, text)
        return None
    sset(ctx, "last_user", sender)
    role, msg = split_role(text)

    # Classify first: a question ("what's on the table?") is never taken as the answer to a pending question.
    intent = await offthread(classify, msg, INTENT_LLM)
    ctx.logger.info(f"[router] role={role} intent={intent}: {msg[:160]}")
    if sender == DEMO_USER:
        demo_edit(ctx, lambda d: d["trace"][0].update(detail=f"intent: {intent}, role: {role}"))

    # A call / text / email the user describes with a number, address or website: ask the Scam Sender Checker
    sig = scam_signal(msg) if role == "user" and intent not in ("scene", "admin") else None
    if sig:
        claimed, contact = sig
        started = await ext_start(ctx, "scam", f"{claimed}: {contact}", sender, f"check “{claimed}: {contact}”",
                                  SCAM_FALLBACK, claimed=claimed, contact=contact)
        return None if started else SCAM_FALLBACK

    # Answer to the pending clarification question (uncertainty resolution). The page sends back the id of
    # the question it showed; a stale id means the message isn't an answer to the current question.
    clar = sget(ctx, "clarify", {}) or {}
    slot = clar.get(sender)
    if role == "user" and slot and intent not in NOT_ANSWERS and answer_to in (None, slot["qid"]):
        clar.pop(sender)
        sset(ctx, "clarify", clar)
        rid = new_job(ctx, user=sender, confirm=True)  # when Memory Store acks, ask the next queued question
        if sender == DEMO_USER:
            demo_edit(ctx, lambda d: d["trace"][0].update(detail=f"answer to question {slot['qid']} ({slot['item']})"))
        await send(ctx, MEMORY, ConfirmEvent(request_id=rid, item=slot["item"], answer=msg), sender,
                   f"confirm where the {slot['item']} is")
        cache_clear(ctx)
        return None

    if intent == "smalltalk":
        return SMALLTALK

    if intent == "scene":
        url = re.search(r"(https?://\S+|data:image/\S+)", msg)
        body = re.sub(r"^\s*(\[scene\]|scene:|\[image\])\s*", "", msg, flags=re.I)
        rid = new_job(ctx, user=sender, watch=demo_get(ctx).get("watch") if sender == DEMO_USER else None)
        await send(ctx, MINIMIZER, MinimizeRequest(request_id=rid, text=None if url else body,
                                                   image_url=url.group(1) if url else None), sender,
                   "image → compress + mask" if url else "scene text → compress + mask")
        return None

    if intent == "question" and DAY_RE.search(msg):  # "What's my day look like?" -> timeline
        if role not in ("user", "guardian", "caregiver"):
            return "Sorry, that information isn't shared with you."
        rid = new_job(ctx, user=sender, role=role, timeline=True)
        await send(ctx, MEMORY, SnapshotRequest(request_id=rid), sender, "read today's appointments and pickups")
        return None

    if intent == "question":
        cached = cache_get(ctx, msg) if role == "user" else None
        if cached:
            if sender == DEMO_USER:
                hop(ctx, "Router", "same question → same calm words (answer cache)")
            return cached  # same question -> same calm words
        rid = new_job(ctx, user=sender, role=role, question=msg)
        await send(ctx, SEARCH, SearchQuery(request_id=rid, question=msg), sender, "plan the search")
        return None

    if intent == "correction":
        rid = new_job(ctx, user=sender)
        await send(ctx, MEMORY, CorrectEvent(request_id=rid, text=msg,
                                             source="caregiver" if role == "caregiver" else "user_said"),
                   sender, "apply correction, keep history")
        cache_clear(ctx)
        return None

    if intent == "admin":
        if role not in ("user", "guardian", "caregiver"):
            return "Sorry, that information isn't shared with you."
        rid = new_job(ctx, user=sender, role=role, summary=True)
        await send(ctx, MEMORY, SnapshotRequest(request_id=rid), sender, "read today's memories")
        return None

    # log
    rid = new_job(ctx, user=sender)
    await send(ctx, MEMORY, AddEvent(request_id=rid, text=msg,
                                     source="caregiver" if role == "caregiver" else "user_said"),
               sender, "store memory")
    cache_clear(ctx)
    return None


@agent.on_message(EventAck)
async def on_ack(ctx: Context, sender: str, msg: EventAck):
    job = job_pop(ctx, msg.request_id)
    if not job or job.get("silent"):
        return
    if job.get("obj") and msg.message.startswith("clarify|"):
        # Memory Store lost track of an item: the question rides on the ack, so it can't arrive late
        _, item, question = (msg.message.split("|", 2) + ["", ""])[:3]
        await ask(ctx, job["user"], item, question)
        return
    if msg.message:
        await reply(ctx, job["user"], msg.message, did=jdid(job))
    if job.get("confirm"):
        await ask_next(ctx, job["user"])


async def ask(ctx: Context, user: str, item: str, question: str):
    """Show a question and make it THE pending one. A new question replaces the slot; an unanswered older
    question about another item goes back to the front of the queue (asked again after this one)."""
    clar = sget(ctx, "clarify", {}) or {}
    queues = sget(ctx, "clarify_queue", {}) or {}
    queue = queues.get(user, [])
    old = clar.get(user)
    if old and canon_item(old["item"]) == canon_item(item):
        old["question"] = question  # same item again: keep one slot, same id
        qid = old["qid"]
    else:
        if old:
            queue.insert(0, [old["item"], old["question"]])
        qid = uuid4().hex[:8]
        clar[user] = {"item": item, "qid": qid, "question": question}
    queues[user] = [x for x in queue if canon_item(x[0]) != canon_item(item)]
    sset(ctx, "clarify", clar)
    sset(ctx, "clarify_queue", queues)
    if user == DEMO_USER:
        hop(ctx, "Memory Store", f"lost track of {item} → ask now")
        demo_edit(ctx, lambda d: d.update(question=question, question_id=qid))
        return
    await ctx.send(user, make_reply(question, end=False))


async def ask_next(ctx: Context, user: str):
    """One question at a time: after an answer, ask the next item that went missing meanwhile."""
    queues = sget(ctx, "clarify_queue", {}) or {}
    q = queues.get(user) or []
    if q and user not in (sget(ctx, "clarify", {}) or {}):
        item, question = q.pop(0)
        sset(ctx, "clarify_queue", queues)
        await ask(ctx, user, item, question)


@agent.on_message(SearchAnswer)
async def on_answer(ctx: Context, sender: str, msg: SearchAnswer):
    job = job_get(ctx, msg.request_id)
    if not job:
        return
    for s in msg.steps:
        ctx.logger.info(f"[search] {s}")
    if job["user"] == DEMO_USER:
        hop(ctx, "Memory Store", "searched by Agentic Search")
        hop(ctx, "Agentic Search", f"answer ready, confidence {msg.confidence}")
        demo_edit(ctx, lambda d: d.update(steps=list(msg.steps)), jdid(job))
    job_update(ctx, msg.request_id, answer=msg.answer, steps=msg.steps, clarifying=msg.needs_clarification)
    # nothing leaves without the Access Guard's approval (and redaction for outside roles)
    await send(ctx, GUARD, AccessCheck(request_id=msg.request_id, requester=job["role"],
                                       data_type=data_type_of(job["question"]), text=msg.answer),
               job["user"], f"can '{job['role']}' see this?")


@agent.on_message(AccessDecision)
async def on_decision(ctx: Context, sender: str, msg: AccessDecision):
    job = job_pop(ctx, msg.request_id)
    if not job:
        return
    did = jdid(job)
    if job["user"] == DEMO_USER:
        hop(ctx, "Access Guard", ("allowed: " if msg.allowed else "denied: ") + msg.reason)
    if not msg.allowed:
        await reply(ctx, job["user"], "Sorry, that information isn't shared with you.", did=did)
        return
    out = msg.redacted_text or job["answer"]
    if job.get("question") == "summary":  # caregiver summary -> AgentDoc (falls back to our own summary)
        if await ext_start(ctx, "summary", out, job["user"], "summarize today's log (already redacted)", out):
            return
    if job["role"] == "user" and not job.get("clarifying"):
        cache_put(ctx, job["question"], out)
    if config.SHOW_STEPS and job.get("steps") and job["user"] != DEMO_USER:  # the web page shows steps itself
        out += "\n\n" + "\n".join(f"🔎 {s}" for s in job["steps"])
    await reply(ctx, job["user"], out, did=did)


@agent.on_message(MinimizeResult)
async def on_minimized(ctx: Context, sender: str, msg: MinimizeResult):
    job = job_pop(ctx, msg.request_id)
    if not job:
        return
    demo_user = job["user"] == DEMO_USER
    if demo_user:
        hop(ctx, "Data Minimizer", msg.report)
        demo_edit(ctx, lambda d: d.update(report=msg.report, summary=msg.summary), jdid(job))
    events = list(msg.object_events)
    tracked = []
    if job.get("watch"):  # live camera frame: no chat reply per frame, just track what's in view
        tracked = watch_track(ctx, job["watch"], msg.structured, {item_name(e["item"]) for e in events})
        events += tracked
        seen = (sget(ctx, "watch", {}) or {}).get("seen", {})
        demo_edit(ctx, lambda d: d.update(objects=[{"item": i, "state": s} for i, s in sorted(seen.items())]))
    if demo_user:  # the page shows exactly what the minimizer returned
        demo_edit(ctx, lambda d: d.update(
            structured=msg.structured,
            object_events=([dict(e, source="Data Minimizer") for e in msg.object_events]
                           + [dict(e, source="Router watch tracking") for e in tracked])), jdid(job))
    else:
        await reply(ctx, job["user"], f"👁 {msg.summary}\n\n🗜 {msg.report}", end=not events)
    if events:
        cache_clear(ctx)  # things moved: cached "where is" answers are stale
    for oe in events:
        if demo_user:
            demo_edit(ctx, lambda d: d.update(events_sent=True))
        rid = new_job(ctx, user=job["user"], obj=True)
        await send(ctx, MEMORY, AddEvent(request_id=rid, event_type="object_event", source="scene",
                                         text=f"{oe['item']}|{oe['status']}|{oe.get('location') or ''}"),
                   job["user"], f"track {oe['item']}: {oe['status'].replace('_', ' ')}")


@agent.on_message(ClarifyRequest)
async def on_clarify(ctx: Context, sender: str, msg: ClarifyRequest):
    # Our own Memory Store puts questions on the EventAck; this path is for other memory stores.
    user = sget(ctx, "last_user")
    if user:
        await ask(ctx, user, msg.item, msg.question)


@agent.on_message(Snapshot)
async def on_snapshot(ctx: Context, sender: str, msg: Snapshot):
    job = job_pop(ctx, msg.request_id)
    if not job:
        return
    if job.get("timeline"):
        today = clock_day()  # the user's day (TIMEZONE), not the server's (hosted agents run on UTC)
        evs = sorted([e for e in msg.events if e.get("status") == "active" and e.get("type") == "appointment"
                      and clock_day(e["time"]) == today], key=lambda e: e["time"])
        lines = []
        for e in evs:
            t = re.search(TIME_RE, e["content"], re.I)
            when = t.group(0).replace("at ", "").strip() if t else f"logged {hhmm(e['time'])}"
            when = when + ":00" if when.isdigit() else when
            lines.append(f"{when}: {second_person(e['content']).rstrip('.')}")
        own = ("Here's your day:\n" + "\n".join(f"• {l}" for l in lines)) if lines else \
            "I don't have any appointments or pickups for today."
        if lines and await ext_start(ctx, "timeline", "Make a simple timeline for today, earliest first, one short "
                                     "line per item, for someone with short-term memory loss:\n" + "\n".join(lines),
                                     job["user"], f"order {len(lines)} event(s) into a timeline", own):
            return
        await reply(ctx, job["user"], own, did=jdid(job))
        return
    if job.get("summary"):
        text = MemoryBook({"events": msg.events, "identity": msg.identity}).daily_summary()
        rid = new_job(ctx, user=job["user"], role=job["role"], question="summary", answer=text)
        await send(ctx, GUARD, AccessCheck(request_id=rid, requester=job["role"], data_type="summary", text=text),
                   job["user"], f"can '{job['role']}' see the summary?")


@agent.on_interval(period=2.0)
async def ext_timeouts(ctx: Context):
    """Bought agents that didn't answer in time: reply with our own answer instead. Also drops jobs older
    than 10 minutes (jobs_load filters them out)."""
    jobs = jobs_load(ctx)
    jobs_save(ctx, jobs)
    for rid in [r for r, j in jobs.items() if j.get("ext") and time.time() > j.get("deadline", 0)]:
        job = job_pop(ctx, rid)
        if job:
            await ext_finish(ctx, job, None)


agent.include(chat_protocol(on_chat), publish_manifest=True)


# [local-only]
# ---------- REST bridge for the demo page: POST http://127.0.0.1:8001/chat (local machine only) ----------
import asyncio
from typing import Optional

demo_lock = asyncio.Lock()


class ChatIn(Model):
    text: str = ""
    role: str = "user"              # user | caregiver | friend | family | guardian
    image: Optional[str] = None     # data:image/jpeg;base64,... from the camera
    watch: Optional[str] = None     # watch-mode session id: a live camera frame (no chat reply, track objects)
    answer_to: Optional[str] = None  # id of the question the page is showing (sent back with the answer)


class ChatOut(Model):
    reply: str
    question: Optional[str] = None  # clarifying question Memento asks right now
    question_id: Optional[str] = None  # id of that question (the page sends it back with the answer)
    pending_question: Optional[str] = None  # item Memento is still waiting to hear about
    pending_question_id: Optional[str] = None  # id of the pending question (None = nothing pending)
    trace: list = []
    steps: list = []
    report: Optional[str] = None
    summary: Optional[str] = None
    objects: list = []              # watch mode: watch-list items in view right now
    structured: Optional[dict] = None   # Data Minimizer structured output for this request
    object_events: list = []        # watch-list events (minimizer + watch tracking)
    vision: bool = False            # Data Minimizer can describe images (VISION_MODEL set)
    recheck: bool = False           # watch mode: an item may have left view; send the next frame even if similar
    ms: int = 0
    timed_out: bool = False


@agent.on_rest_post("/chat", ChatIn, ChatOut)
async def rest_chat(ctx: Context, req: ChatIn) -> ChatOut:
    async with demo_lock:  # one demo request at a time keeps the collected trace clean
        t0 = time.time()
        did = str(uuid4())
        sset(ctx, "demo", {"id": did, "replies": [], "question": None, "question_id": None,
                           "trace": [{"agent": "Router", "detail": ""}], "steps": [], "report": None,
                           "summary": None, "watch": req.watch if req.image else None, "objects": [],
                           "events_sent": False, "structured": None, "object_events": []})
        text = req.text.strip()
        if req.image:
            text = f"[scene] {req.image}"
        elif req.role and req.role != "user" and split_role(text)[0] == "user":
            text = f"{req.role}: {text}"
        timed_out = False
        try:
            direct = await on_chat(ctx, DEMO_USER, text, req.answer_to)
            if direct:
                await reply(ctx, DEMO_USER, direct, did=did)
            # wait until every job this request started has finished (or time runs out)
            while any(j.get("demo") == did for j in jobs_load(ctx).values()):
                if time.time() - t0 > DEMO_TIMEOUT:
                    timed_out = True
                    break
                await asyncio.sleep(0.1)
        except Exception as e:  # never break the page
            ctx.logger.exception(f"[demo] {e}")
            await reply(ctx, DEMO_USER, "Sorry, something went wrong on my side. Please try again.", did=did)
        hop(ctx, "Router", "reply to user")
        d = demo_get(ctx)
        out = "\n\n".join(r for r in d.get("replies", []) if r) or (
            "Still thinking… the other agents are slow right now." if timed_out else "")
        slot = (sget(ctx, "clarify", {}) or {}).get(DEMO_USER) or {}
        watch = sget(ctx, "watch", {}) or {}
        res = ChatOut(reply=out, question=d.get("question"), question_id=d.get("question_id"),
                      pending_question=slot.get("item"), pending_question_id=slot.get("qid"),
                      trace=d.get("trace", []), steps=d.get("steps", []), report=d.get("report"),
                      summary=d.get("summary"), objects=d.get("objects", []), vision=config.vision_ready(),
                      structured=d.get("structured"), object_events=d.get("object_events", []),
                      recheck=bool(req.watch and watch.get("missing")),
                      ms=int((time.time() - t0) * 1000), timed_out=timed_out)
        jobs = jobs_load(ctx)
        for j in jobs.values():
            if j.get("demo") == did:
                j["demo"] = None  # late replies to a timed-out request are dropped quietly
        jobs_save(ctx, jobs)
        d["id"] = None
        sset(ctx, "demo", d)
        return res


class ResetIn(Model):
    memory: bool = False   # also clear the Memory Store (by message: used when it's the hosted one)


class ResetOut(Model):
    ok: bool
    cleared: int = 0
    error: Optional[str] = None


@agent.on_message(ResetDone)
async def on_reset_done(ctx: Context, sender: str, msg: ResetDone):
    job = job_pop(ctx, msg.request_id)
    if job and job.get("reset"):
        sset(ctx, "reset_done", {"rid": msg.request_id, "cleared": msg.cleared})


@agent.on_rest_post("/reset", ResetIn, ResetOut)
async def rest_reset(ctx: Context, req: ResetIn) -> ResetOut:
    for key, empty in (("clarify", {}), ("clarify_queue", {}), ("cache", {}), ("watch", WATCH_EMPTY)):
        v = sget(ctx, key, empty) or empty
        if isinstance(v, dict) and key in ("clarify", "clarify_queue"):
            v.pop(DEMO_USER, None)
        else:
            v = empty
        sset(ctx, key, v)
    if not req.memory:
        return ResetOut(ok=True)
    rid = job_new(ctx, reset=True)
    await ctx.send(MEMORY, ResetMemory(request_id=rid))
    t0 = time.time()
    while time.time() - t0 < DEMO_TIMEOUT:
        done = sget(ctx, "reset_done", {}) or {}
        if done.get("rid") == rid:
            return ResetOut(ok=True, cleared=done.get("cleared", 0))
        await asyncio.sleep(0.2)
    job_pop(ctx, rid)
    return ResetOut(ok=False, error="Memory Store didn't confirm the reset in time")


if __name__ == "__main__":
    print("Conversation Router address:", agent.address)
    agent.run()
# [/local-only]
