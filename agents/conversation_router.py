"""Conversation Router agent: the front door. Talk to this one in ASI:One.
It classifies each message and coordinates Memory Store, Agentic Search, Access Guard and Data Minimizer."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import re
from uuid import uuid4

from uagents import Agent, Context

from core.guard import data_type_of
from core.memory import MemoryBook
from core.router import SMALLTALK, AnswerCache, classify, split_role
from shared import config
from shared.chat import chat_protocol, make_reply
from shared.models import (AccessCheck, AccessDecision, AddEvent, ClarifyRequest, ConfirmEvent, CorrectEvent,
                           EventAck, MinimizeRequest, MinimizeResult, SearchAnswer, SearchQuery, Snapshot,
                           SnapshotRequest)

agent = Agent(name="conversation_router", seed=config.seed("router"), port=config.port("router"), mailbox=True)
MEMORY, SEARCH, GUARD, MINIMIZER = (config.address(n) for n in ("memory", "search", "guard", "minimizer"))
LLM = config.llm if config.LLM_API_KEY else None

jobs = {}           # request_id -> {"user": addr, "role": str, "question": str, ...}
clarify = {}        # user addr -> item waiting for an answer
last_user = {"addr": None}
cache = AnswerCache()


def new_job(**kw) -> str:
    rid = str(uuid4())
    jobs[rid] = kw
    return rid


async def on_chat(ctx: Context, sender: str, text: str):
    last_user["addr"] = sender
    role, msg = split_role(text)

    # 1) Answer to a clarification question we asked (uncertainty resolution)
    if role == "user" and sender in clarify:
        item = clarify.pop(sender)
        rid = new_job(user=sender)
        await ctx.send(MEMORY, ConfirmEvent(request_id=rid, item=item, answer=msg))
        cache.clear()
        return None

    intent = classify(msg, LLM)
    ctx.logger.info(f"[router] role={role} intent={intent}: {msg}")

    if intent == "smalltalk":
        return SMALLTALK

    if intent == "scene":
        url = re.search(r"(https?://\S+|data:image/\S+)", msg)
        body = re.sub(r"^\s*(\[scene\]|scene:|\[image\])\s*", "", msg, flags=re.I)
        rid = new_job(user=sender)
        await ctx.send(MINIMIZER, MinimizeRequest(request_id=rid, text=None if url else body,
                                                  image_url=url.group(1) if url else None))
        return None

    if intent == "question":
        if role == "user" and cache.get(msg):
            return cache.get(msg)  # same question -> same calm words
        rid = new_job(user=sender, role=role, question=msg)
        await ctx.send(SEARCH, SearchQuery(request_id=rid, question=msg))
        return None

    if intent == "correction":
        rid = new_job(user=sender)
        await ctx.send(MEMORY, CorrectEvent(request_id=rid, text=msg,
                                            source="caregiver" if role == "caregiver" else "user_said"))
        cache.clear()
        return None

    if intent == "admin":
        if role not in ("user", "guardian", "caregiver"):
            return "Sorry, that information isn't shared with you."
        rid = new_job(user=sender, role=role, summary=True)
        await ctx.send(MEMORY, SnapshotRequest(request_id=rid))
        return None

    # log
    rid = new_job(user=sender)
    await ctx.send(MEMORY, AddEvent(request_id=rid, text=msg,
                                    source="caregiver" if role == "caregiver" else "user_said"))
    cache.clear()
    return None


@agent.on_message(EventAck)
async def on_ack(ctx: Context, sender: str, msg: EventAck):
    job = jobs.pop(msg.request_id, None)
    if job and msg.message:
        await ctx.send(job["user"], make_reply(msg.message))


@agent.on_message(SearchAnswer)
async def on_answer(ctx: Context, sender: str, msg: SearchAnswer):
    job = jobs.get(msg.request_id)
    if not job:
        return
    for s in msg.steps:
        ctx.logger.info(f"[search] {s}")
    job.update(answer=msg.answer, steps=msg.steps, clarifying=msg.needs_clarification)
    # nothing leaves without the Access Guard's approval (and redaction for outside roles)
    await ctx.send(GUARD, AccessCheck(request_id=msg.request_id, requester=job["role"],
                                      data_type=data_type_of(job["question"]), text=msg.answer))


@agent.on_message(AccessDecision)
async def on_decision(ctx: Context, sender: str, msg: AccessDecision):
    job = jobs.pop(msg.request_id, None)
    if not job:
        return
    if not msg.allowed:
        await ctx.send(job["user"], make_reply("Sorry, that information isn't shared with you."))
        return
    out = msg.redacted_text or job["answer"]
    if job["role"] == "user" and not job.get("clarifying"):
        cache.put(job["question"], out)
    if config.SHOW_STEPS and job.get("steps"):
        out += "\n\n" + "\n".join(f"🔎 {s}" for s in job["steps"])
    await ctx.send(job["user"], make_reply(out))


@agent.on_message(MinimizeResult)
async def on_minimized(ctx: Context, sender: str, msg: MinimizeResult):
    job = jobs.pop(msg.request_id, None)
    if not job:
        return
    await ctx.send(job["user"], make_reply(f"👁 {msg.summary}\n\n🗜 {msg.report}", end=not msg.object_events))
    for oe in msg.object_events:
        rid = new_job(user=job["user"])
        await ctx.send(MEMORY, AddEvent(request_id=rid, event_type="object_event", source="scene",
                                        text=f"{oe['item']}|{oe['status']}|{oe.get('location') or ''}"))


@agent.on_message(ClarifyRequest)
async def on_clarify(ctx: Context, sender: str, msg: ClarifyRequest):
    user = last_user["addr"]
    if user:
        clarify[user] = msg.item
        await ctx.send(user, make_reply(msg.question, end=False))


@agent.on_message(Snapshot)
async def on_snapshot(ctx: Context, sender: str, msg: Snapshot):
    job = jobs.pop(msg.request_id, None)
    if job and job.get("summary"):
        text = MemoryBook({"events": msg.events, "identity": msg.identity}).daily_summary()
        await ctx.send(GUARD, AccessCheck(request_id=(rid := new_job(user=job["user"], role=job["role"],
                                                                          question="summary", answer=text)),
                                          requester=job["role"], data_type="summary", text=text))


agent.include(chat_protocol(on_chat), publish_manifest=True)

if __name__ == "__main__":
    print("Conversation Router address:", agent.address)
    agent.run()
