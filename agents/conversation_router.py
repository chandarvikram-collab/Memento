"""Conversation Router agent: the front door. Talk to this one in ASI:One.
It classifies each message and coordinates Memory Store, Agentic Search, Access Guard and Data Minimizer.
It also exposes POST /chat on its local port (8001) for the demo web page (demo/server.py)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import asyncio
import re
import time
from typing import Optional
from uuid import uuid4

from uagents import Agent, Context, Model

from core.guard import data_type_of
from core.memory import MemoryBook, canon_item, item_label
from core.memory import TIME_RE, hhmm
from core.router import SMALLTALK, AnswerCache, classify, split_role
from core.search import second_person
from shared import config
from shared.chat import chat_protocol, make_reply
from shared.models import (AccessCheck, AccessDecision, AddEvent, ClarifyRequest, ConfirmEvent, CorrectEvent,
                           EventAck, MinimizeRequest, MinimizeResult, SearchAnswer, SearchQuery, Snapshot,
                           SnapshotRequest)

agent = Agent(name="conversation_router", seed=config.seed("router"), port=config.port("router"), mailbox=True,
              resolve=config.resolver())
MEMORY, SEARCH, GUARD, MINIMIZER = (config.address(n) for n in ("memory", "search", "guard", "minimizer"))
NAMES = {MEMORY: "Memory Store", SEARCH: "Agentic Search", GUARD: "Access Guard", MINIMIZER: "Data Minimizer"}
LLM = config.llm if config.LLM_API_KEY else None
INTENT_LLM = config.parse_llm if config.PARSE_KEY else LLM  # one-word intent, temperature 0; rules as fallback

jobs = {}           # request_id -> {"user": addr, "role": str, "question": str, ...}
clarify = {}        # user addr -> {"item", "qid", "question"}: the ONE question currently shown and pending
clarify_queue = {}  # user addr -> [(item, question)] asked after the current one is answered
NOT_ANSWERS = {"question", "scene", "admin", "smalltalk"}  # these never count as an answer to a pending question
last_user = {"addr": None}
cache = AnswerCache()

# ---------- Agents bought from other builders (generic external-agent adapter) ----------
EXT = config.BOUGHT
ext_waiters = {}    # external agent address -> [Future] waiting for its next text reply
BOUGHT_ADDRS = {b["address"]: b["name"] for b in EXT.values() if b["address"]}
EXT_LOG = pathlib.Path(__file__).resolve().parent.parent / "external_replies.log"  # gitignored: what bought agents said


def ext_log(addr: str, text: str):
    try:
        with EXT_LOG.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {BOUGHT_ADDRS.get(addr, addr)}: {text[:600]!r}\n")
    except OSError:
        pass


def agentdoc_text(raw: str) -> str:
    """AgentDoc replies with JSON {"result": {"summary": [{"text": ...}]}}: turn it into bullet points."""
    import json
    try:
        d = json.loads(raw)
        items = [x.get("text", "").strip() for x in (d.get("result") or {}).get("summary", []) if isinstance(x, dict)]
        items = [i for i in items if i]
        return "\n".join(f"• {i}" for i in items) if items else ""
    except (ValueError, AttributeError):
        return raw.strip()


async def ask_external(ctx: Context, key: str, text: str) -> Optional[str]:
    """Send a ChatMessage (TextContent) to a bought agent and wait for its text reply.
    Returns None on timeout / error / no address, so the caller falls back to Memento's own answer."""
    addr = EXT[key]["address"]
    if not addr:
        return None
    fut = asyncio.get_running_loop().create_future()
    ext_waiters.setdefault(addr, []).append(fut)
    ext_log(addr, ">> " + text)
    async def send_and_wait():
        await ctx.send(addr, make_reply(text, end=False))
        return await fut
    try:  # one overall limit: finding/sending to the agent + its reply
        out = await asyncio.wait_for(send_and_wait(), config.EXTERNAL_TIMEOUT)
        return (out or "").strip() or None
    except Exception as e:  # timeout, unreachable agent, ...: never break the demo
        ctx.logger.warning(f"[external] {EXT[key]['name']}: {type(e).__name__} {e}")
        return None
    finally:
        if fut in ext_waiters.get(addr, []):
            ext_waiters[addr].remove(fut)


def ext_hop(key: str, detail: str) -> dict:
    """A step by a bought agent in the Behind-the-scenes trace; its status is updated when it answers."""
    entry = {"agent": EXT[key]["name"], "detail": detail, "bought": True, "status": "working"}
    if demo["id"]:
        demo["trace"].append(entry)
    return entry


def background(ctx: Context, user: str, work):
    """Run a slow external call without blocking this agent's message loop. It counts as a job, so the demo
    page's request waits for it (and its reply) like for any other agent."""
    rid = new_job(user=user, ext=True)
    did = demo["id"]

    async def run():
        try:
            text = await work()
            if text and (user != DEMO_USER or demo["id"] == did):
                await reply(ctx, user, text)
        except Exception as e:
            ctx.logger.exception(f"[external] {e}")
        finally:
            jobs.pop(rid, None)
    asyncio.create_task(run())


CONTACT_RE = re.compile(r"(\+?\d[\d\s().-]{6,}\d)|([\w.+-]+@[\w-]+\.[\w.]+)|"
                        r"\b((?:[a-z0-9-]+\.)+(?:com|net|org|io|co|info|biz|xyz|us|top|app|online|site|me))\b", re.I)
SCAM_WORDS = re.compile(r"\b(call(?:ed|ing|s)?|text(?:ed|s)?|e-?mail(?:ed|s)?|says?|saying|said|bank|locked|prize|"
                        r"won|winner|refund|irs|gift cards?|verify|suspended|password|code)\b", re.I)
RISKY = re.compile(r"high[\s_-]*risk|suspicious|scam|fraud", re.I)
DAY_RE = re.compile(r"\b(my day|what'?s next|whats next|today'?s (?:plan|plans|schedule|appointments)|"
                    r"what do i have (?:on |planned |going on )?today|plans? (?:for )?today|schedule (?:for )?today|"
                    r"what(?:'s| is) (?:happening|on) today)\b", re.I)


def scam_signal(msg: str):
    """'Someone called from 408-555-0199 saying my bank account is locked' -> ('Bank', '408-555-0199')."""
    m = CONTACT_RE.search(msg)
    if not m or not SCAM_WORDS.search(msg):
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


async def scam_check(ctx: Context, user: str, claimed: str, contact: str) -> str:
    entry = ext_hop("scam", f"check “{claimed}: {contact}”")
    verdict = await ask_external(ctx, "scam", f"{claimed}: {contact}")
    if verdict is None:
        entry.update(status="timeout", detail="no answer in time → fell back to our own")
        return ("I couldn't check that number right now. To be safe, don't call back or share anything "
                "until your caregiver has had a look.")
    short = verdict.splitlines()[0][:90]
    if RISKY.search(verdict) and not re.search(r"\b(not (?:a )?(?:scam|suspicious)|low[\s_-]*risk|safe)\b", verdict, re.I):
        entry.update(status="done", detail=f"verdict: {short}")
        rid = new_job(user=user, silent=True)
        await send(ctx, MEMORY, AddEvent(request_id=rid, source="system",
                                         text=f"Caregiver alert: possible scam from {contact} (claimed to be {claimed}). "
                                              f"Scam Sender Checker: {short}"),
                   user, "log a caregiver alert")
        return "That looks like a scam. Don't call back or share anything. I've let your caregiver know."
    entry.update(status="done", detail=f"verdict: {short}")
    return ("The scam checker didn't flag that one, so it looks OK. Still, be careful: never share passwords, "
            "codes or bank details on the phone.")

# ---------- Demo web page bridge ----------
DEMO_USER = "demo-user"   # fixed id for the local web page (not a real agent address)
DEMO_TIMEOUT = 25
demo = {"id": None, "replies": [], "question": None, "trace": [], "steps": [], "report": None, "summary": None,
        "watch": None, "objects": [], "structured": None, "object_events": []}
demo_lock = asyncio.Lock()

# Watch mode (continuous camera): remember which watch-list items were in view in the previous frames, so an
# item that disappears ("ID went into the pocket") is noticed even if one frame's description doesn't say so.
watch = {"session": None, "frame": 0, "seen": {}, "missing": {}, "prev_visible": set()}
CARD_ITEMS = {"ID"}          # small flat things that vanish into a wallet
CARD_HOLDERS = {"wallet"}


def item_name(o: str) -> str:
    """Canonical display name: 'driver's license' / 'id card' -> 'ID', 'pill bottle' -> 'pills'."""
    return item_label(canon_item(o))


def watch_track(session: str, structured: dict, already: set) -> list:
    """Compare this frame's watch_items (from the vision model) with what was in view before.
    - explicitly put away / out of view: with a location -> 'placed', without -> 'left_view' (Memento asks)
    - just not listed any more: must be missing in 2 frames in a row (one missed frame is not enough)
    - a card that disappears while the wallet is in view went into the wallet (no question)"""
    if watch["session"] != session:
        watch.update(session=session, frame=0, seen={}, missing={}, prev_visible=set())
    watch["frame"] += 1
    items = structured.get("watch_items")
    if items is None:  # no strict-JSON vision reply: nothing reliable to track
        return []
    now = {item_name(wi["item"]): wi for wi in items}
    visible = {i for i, wi in now.items() if wi.get("state") in ("in_hand", "visible")}
    holders_in_view = (visible | watch["prev_visible"]) & CARD_HOLDERS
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
    watch["prev_visible"] = visible
    return gone


def new_job(**kw) -> str:
    rid = str(uuid4())
    if kw.get("user") == DEMO_USER:
        kw["demo"] = demo["id"]
    jobs[rid] = kw
    return rid


def hop(agent_name: str, detail: str = ""):
    if demo["id"]:
        demo["trace"].append({"agent": agent_name, "detail": detail})


async def send(ctx: Context, to: str, msg: Model, user: str = None, detail: str = ""):
    if user == DEMO_USER:
        hop(NAMES.get(to, to), detail)
    await ctx.send(to, msg)


async def reply(ctx: Context, user: str, text: str, end: bool = True):
    if user == DEMO_USER:
        if demo["id"]:
            demo["replies"].append(text)
        return
    await ctx.send(user, make_reply(text, end=end))


async def on_chat(ctx: Context, sender: str, text: str, answer_to: str = None):
    # A reply from a bought agent we're waiting on: hand it to the waiting call, never treat it as a user
    if sender in BOUGHT_ADDRS:
        ext_log(sender, text)
    waiting = [f for f in ext_waiters.get(sender, []) if not f.done()]
    if waiting:
        waiting[0].set_result(text)
        return None
    if sender in {b["address"] for b in EXT.values() if b["address"]}:
        return None  # a late or extra message from a bought agent: ignore quietly
    last_user["addr"] = sender
    role, msg = split_role(text)

    # Classify first: a question ("what's on the table?") is never taken as the answer to a pending question.
    intent = await asyncio.to_thread(classify, msg, INTENT_LLM)
    ctx.logger.info(f"[router] role={role} intent={intent}: {msg[:160]}")
    if sender == DEMO_USER:
        demo["trace"][0]["detail"] = f"intent: {intent}, role: {role}"

    # A call / text / email the user describes with a number, address or website: ask the Scam Sender Checker
    sig = scam_signal(msg) if role == "user" and intent not in ("scene", "admin") else None
    if sig:
        background(ctx, sender, lambda: scam_check(ctx, sender, *sig))
        return None

    # Answer to the pending clarification question (uncertainty resolution). The page sends back the id of
    # the question it showed; a stale id means the message isn't an answer to the current question.
    slot = clarify.get(sender)
    if role == "user" and slot and intent not in NOT_ANSWERS and answer_to in (None, slot["qid"]):
        clarify.pop(sender)
        rid = new_job(user=sender, confirm=True)  # when Memory Store acks, ask the next queued question
        if sender == DEMO_USER:
            demo["trace"][0]["detail"] = f"answer to question {slot['qid']} ({slot['item']})"
        await send(ctx, MEMORY, ConfirmEvent(request_id=rid, item=slot["item"], answer=msg), sender,
                   f"confirm where the {slot['item']} is")
        cache.clear()
        return None

    if intent == "smalltalk":
        return SMALLTALK

    if intent == "scene":
        url = re.search(r"(https?://\S+|data:image/\S+)", msg)
        body = re.sub(r"^\s*(\[scene\]|scene:|\[image\])\s*", "", msg, flags=re.I)
        rid = new_job(user=sender, watch=demo["watch"] if sender == DEMO_USER else None)
        await send(ctx, MINIMIZER, MinimizeRequest(request_id=rid, text=None if url else body,
                                                   image_url=url.group(1) if url else None), sender,
                   "image → compress + mask" if url else "scene text → compress + mask")
        return None

    if intent == "question" and DAY_RE.search(msg):  # "What's my day look like?" -> timeline
        if role not in ("user", "guardian", "caregiver"):
            return "Sorry, that information isn't shared with you."
        rid = new_job(user=sender, role=role, timeline=True)
        await send(ctx, MEMORY, SnapshotRequest(request_id=rid), sender, "read today's appointments and pickups")
        return None

    if intent == "question":
        if role == "user" and cache.get(msg):
            if sender == DEMO_USER:
                hop("Router", "same question → same calm words (answer cache)")
            return cache.get(msg)  # same question -> same calm words
        rid = new_job(user=sender, role=role, question=msg)
        await send(ctx, SEARCH, SearchQuery(request_id=rid, question=msg), sender, "plan the search")
        return None

    if intent == "correction":
        rid = new_job(user=sender)
        await send(ctx, MEMORY, CorrectEvent(request_id=rid, text=msg,
                                             source="caregiver" if role == "caregiver" else "user_said"),
                   sender, "apply correction, keep history")
        cache.clear()
        return None

    if intent == "admin":
        if role not in ("user", "guardian", "caregiver"):
            return "Sorry, that information isn't shared with you."
        rid = new_job(user=sender, role=role, summary=True)
        await send(ctx, MEMORY, SnapshotRequest(request_id=rid), sender, "read today's memories")
        return None

    # log
    rid = new_job(user=sender)
    await send(ctx, MEMORY, AddEvent(request_id=rid, text=msg,
                                     source="caregiver" if role == "caregiver" else "user_said"),
               sender, "store memory")
    cache.clear()
    return None


@agent.on_message(EventAck)
async def on_ack(ctx: Context, sender: str, msg: EventAck):
    job = jobs.pop(msg.request_id, None)
    if job and job.get("silent"):
        return
    if job and job.get("obj") and msg.message.startswith("clarify|"):
        # Memory Store lost track of an item: the question rides on the ack, so it can't arrive late
        _, item, question = (msg.message.split("|", 2) + ["", ""])[:3]
        await ask(ctx, job["user"], item, question)
        return
    if job and msg.message:
        await reply(ctx, job["user"], msg.message)
    if job and job.get("confirm"):
        await ask_next(ctx, job["user"])


async def ask(ctx: Context, user: str, item: str, question: str):
    """Show a question and make it THE pending one. A new question replaces the slot; an unanswered older
    question about another item goes back to the front of the queue (asked again after this one)."""
    old = clarify.get(user)
    if old and canon_item(old["item"]) == canon_item(item):
        old["question"] = question  # same item again: keep one slot, same id
        qid = old["qid"]
    else:
        if old:
            clarify_queue.setdefault(user, []).insert(0, (old["item"], old["question"]))
        qid = uuid4().hex[:8]
        clarify[user] = {"item": item, "qid": qid, "question": question}
    q = clarify_queue.get(user) or []
    clarify_queue[user] = [x for x in q if canon_item(x[0]) != canon_item(item)]
    if user == DEMO_USER:
        hop("Memory Store", f"lost track of {item} → ask now")
        if demo["id"]:
            demo["question"], demo["question_id"] = question, qid
        return
    await ctx.send(user, make_reply(question, end=False))


async def ask_next(ctx: Context, user: str):
    """One question at a time: after an answer, ask the next item that went missing meanwhile."""
    q = clarify_queue.get(user) or []
    if q and user not in clarify:
        item, question = q.pop(0)
        await ask(ctx, user, item, question)


@agent.on_message(SearchAnswer)
async def on_answer(ctx: Context, sender: str, msg: SearchAnswer):
    job = jobs.get(msg.request_id)
    if not job:
        return
    for s in msg.steps:
        ctx.logger.info(f"[search] {s}")
    if job["user"] == DEMO_USER:
        hop("Memory Store", "searched by Agentic Search")
        hop("Agentic Search", f"answer ready, confidence {msg.confidence}")
        demo["steps"] = list(msg.steps)
    job.update(answer=msg.answer, steps=msg.steps, clarifying=msg.needs_clarification)
    # nothing leaves without the Access Guard's approval (and redaction for outside roles)
    await send(ctx, GUARD, AccessCheck(request_id=msg.request_id, requester=job["role"],
                                       data_type=data_type_of(job["question"]), text=msg.answer),
               job["user"], f"can '{job['role']}' see this?")


@agent.on_message(AccessDecision)
async def on_decision(ctx: Context, sender: str, msg: AccessDecision):
    job = jobs.pop(msg.request_id, None)
    if not job:
        return
    if job["user"] == DEMO_USER:
        hop("Access Guard", ("allowed: " if msg.allowed else "denied: ") + msg.reason)
    if not msg.allowed:
        await reply(ctx, job["user"], "Sorry, that information isn't shared with you.")
        return
    out = msg.redacted_text or job["answer"]
    if job.get("question") == "summary" and EXT["summary"]["address"]:  # caregiver summary -> AgentDoc
        user = job["user"]

        async def summarize():
            entry = ext_hop("summary", "summarize today's log (already redacted)")
            s = await ask_external(ctx, "summary", out)  # AgentDoc summarizes the document it is sent
            s = agentdoc_text(s) if s else None
            if not s:
                entry.update(status="timeout", detail="no answer in time → fell back to our own")
                return out
            entry.update(status="done", detail="summary ready")
            return f"{s}\n\n(Summary by AgentDoc)"
        background(ctx, user, summarize)
        return
    if job["role"] == "user" and not job.get("clarifying"):
        cache.put(job["question"], out)
    if config.SHOW_STEPS and job.get("steps") and job["user"] != DEMO_USER:  # the web page shows steps itself
        out += "\n\n" + "\n".join(f"🔎 {s}" for s in job["steps"])
    await reply(ctx, job["user"], out)


@agent.on_message(MinimizeResult)
async def on_minimized(ctx: Context, sender: str, msg: MinimizeResult):
    job = jobs.pop(msg.request_id, None)
    if not job:
        return
    if job["user"] == DEMO_USER:
        hop("Data Minimizer", msg.report)
        demo["report"], demo["summary"] = msg.report, msg.summary
    events = list(msg.object_events)
    tracked = []
    if job.get("watch"):  # live camera frame: no chat reply per frame, just track what's in view
        tracked = watch_track(job["watch"], msg.structured, {item_name(e["item"]) for e in events})
        events += tracked
        demo["objects"] = [{"item": i, "state": s} for i, s in sorted(watch["seen"].items())]
    if job["user"] == DEMO_USER:  # the page shows exactly what the minimizer returned
        demo["structured"] = msg.structured
        demo["object_events"] = ([dict(e, source="Data Minimizer") for e in msg.object_events]
                                 + [dict(e, source="Router watch tracking") for e in tracked])
    else:
        await reply(ctx, job["user"], f"👁 {msg.summary}\n\n🗜 {msg.report}", end=not events)
    if events:
        cache.clear()  # things moved: cached "where is" answers are stale
    for oe in events:
        if job["user"] == DEMO_USER:
            demo["events_sent"] = True
        rid = new_job(user=job["user"], obj=True)
        await send(ctx, MEMORY, AddEvent(request_id=rid, event_type="object_event", source="scene",
                                         text=f"{oe['item']}|{oe['status']}|{oe.get('location') or ''}"),
                   job["user"], f"track {oe['item']}: {oe['status'].replace('_', ' ')}")


@agent.on_message(ClarifyRequest)
async def on_clarify(ctx: Context, sender: str, msg: ClarifyRequest):
    # Our own Memory Store puts questions on the EventAck; this path is for other memory stores.
    user = last_user["addr"]
    if user:
        await ask(ctx, user, msg.item, msg.question)


@agent.on_message(Snapshot)
async def on_snapshot(ctx: Context, sender: str, msg: Snapshot):
    job = jobs.pop(msg.request_id, None)
    if job and job.get("timeline"):
        today = time.strftime("%Y-%m-%d")
        evs = sorted([e for e in msg.events if e.get("status") == "active" and e.get("type") == "appointment"
                      and time.strftime("%Y-%m-%d", time.localtime(e["time"])) == today], key=lambda e: e["time"])
        lines = []
        for e in evs:
            t = re.search(TIME_RE, e["content"], re.I)
            when = t.group(0).replace("at ", "").strip() if t else f"logged {hhmm(e['time'])}"
            when = when + ":00" if when.isdigit() else when
            lines.append(f"{when}: {second_person(e['content']).rstrip('.')}")
        own = ("Here's your day:\n" + "\n".join(f"• {l}" for l in lines)) if lines else \
            "I don't have any appointments or pickups for today."
        if not lines or not EXT["timeline"]["address"]:
            await reply(ctx, job["user"], own)
            return

        async def timeline():
            entry = ext_hop("timeline", f"order {len(lines)} event(s) into a timeline")
            t = await ask_external(ctx, "timeline", "Make a simple timeline for today, earliest first, one short "
                                   "line per item, for someone with short-term memory loss:\n" + "\n".join(lines))
            if not t:
                entry.update(status="timeout", detail="no answer in time → fell back to our own")
                return own
            entry.update(status="done", detail="timeline ready")
            return f"{t}\n\n(Timeline by DEADLINEDESK)"
        background(ctx, job["user"], timeline)
        return
    if job and job.get("summary"):
        text = MemoryBook({"events": msg.events, "identity": msg.identity}).daily_summary()
        await send(ctx, GUARD, AccessCheck(request_id=(rid := new_job(user=job["user"], role=job["role"],
                                                                           question="summary", answer=text)),
                                           requester=job["role"], data_type="summary", text=text),
                   job["user"], f"can '{job['role']}' see the summary?")


agent.include(chat_protocol(on_chat), publish_manifest=True)


# ---------- REST bridge for the demo page: POST http://127.0.0.1:8001/chat (local machine only) ----------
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
        demo.update(id=str(uuid4()), replies=[], question=None, question_id=None,
                    trace=[{"agent": "Router", "detail": ""}],
                    steps=[], report=None, summary=None, watch=req.watch if req.image else None, objects=[],
                    events_sent=False, structured=None, object_events=[])
        text = req.text.strip()
        if req.image:
            text = f"[scene] {req.image}"
        elif req.role and req.role != "user" and split_role(text)[0] == "user":
            text = f"{req.role}: {text}"
        is_scene = text.lower().startswith(("[scene]", "scene:", "[image]"))
        timed_out = False
        try:
            direct = await on_chat(ctx, DEMO_USER, text, req.answer_to)
            if direct:
                demo["replies"].append(direct)
            # wait until every job this request started has finished (or time runs out)
            while any(j.get("demo") == demo["id"] for j in jobs.values()):
                if time.time() - t0 > DEMO_TIMEOUT:
                    timed_out = True
                    break
                await asyncio.sleep(0.1)
        except Exception as e:  # never break the page
            ctx.logger.exception(f"[demo] {e}")
            demo["replies"].append("Sorry, something went wrong on my side. Please try again.")
        hop("Router", "reply to user")
        out = "\n\n".join(r for r in demo["replies"] if r) or (
            "Still thinking… the other agents are slow right now." if timed_out else "")
        slot = clarify.get(DEMO_USER) or {}
        res = ChatOut(reply=out, question=demo["question"], question_id=demo["question_id"],
                      pending_question=slot.get("item"), pending_question_id=slot.get("qid"),
                      trace=demo["trace"], steps=demo["steps"], report=demo["report"], summary=demo["summary"],
                      objects=demo["objects"], vision=config.vision_ready(),
                      structured=demo["structured"], object_events=demo["object_events"],
                      recheck=bool(req.watch and watch["missing"]),
                      ms=int((time.time() - t0) * 1000), timed_out=timed_out)
        for rid in [r for r, j in jobs.items() if j.get("demo") == demo["id"]]:
            jobs[rid]["demo"] = None  # late replies to a timed-out request are dropped quietly
        demo["id"] = None
        return res


class ResetOut(Model):
    ok: bool


@agent.on_rest_post("/reset", ChatIn, ResetOut)
async def rest_reset(ctx: Context, req: ChatIn) -> ResetOut:
    clarify.pop(DEMO_USER, None)
    clarify_queue.pop(DEMO_USER, None)
    cache.clear()
    watch.update(session=None, frame=0, seen={}, missing={}, prev_visible=set())
    return ResetOut(ok=True)


if __name__ == "__main__":
    print("Conversation Router address:", agent.address)
    agent.run()
