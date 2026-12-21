"""Memory Store agent: trustworthy memory with corrections, confidence and uncertainty resolution."""
# [local-only]
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
# [/local-only]

import asyncio

from uagents import Agent, Context, Model

from core.memory import MemoryBook
from core.router import classify
from shared import config
from shared.chat import chat_protocol
from shared.models import (AddEvent, ClarifyRequest, ConfirmEvent, CorrectEvent, EventAck, ResetDone,
                           ResetMemory, Snapshot, SnapshotRequest)
from shared.runtime import offthread, sget, sset

# [local-only]
agent = Agent(name="memory_store", seed=config.seed("memory"), port=config.port("memory"), mailbox=True,
              resolve=config.resolver())
# [/local-only]


ROUTERS = config.router_addresses()  # our Router(s): hosted, plus the laptop's Router for the demo page
book_lock = asyncio.Lock()  # load -> change -> save one message at a time (LLM parsing must not lose updates)


def load(ctx: Context) -> MemoryBook:
    book = MemoryBook(sget(ctx, "book"))
    book.ask = config.parse_json  # LLM parsing of answers / item moves (None-safe: falls back to rules)
    return book


def save(ctx: Context, book: MemoryBook):
    sset(ctx, "book", book.to_dict())


@agent.on_message(AddEvent)
async def add_event(ctx: Context, sender: str, msg: AddEvent):
    if msg.event_type == "object_event":  # from Data Minimizer via Router: "item|status|location"
        item, status, loc = (msg.text.split("|") + ["", "", ""])[:3]
        async with book_lock:
            book = load(ctx)
            question = book.object_event(item, status, loc or None)
            save(ctx, book)
        if question and sender in ROUTERS:  # our Router: the question rides on the ack (never arrives late)
            await ctx.send(sender, EventAck(request_id=msg.request_id, message=f"clarify|{item}|{question}"))
            return
        if question:
            await ctx.send(sender, ClarifyRequest(item=item, question=question))
        await ctx.send(sender, EventAck(request_id=msg.request_id, message=""))
        return
    async with book_lock:
        book = load(ctx)
        reply = await offthread(book.log, msg.text, msg.source, msg.confidence, msg.who, msg.event_type)
        save(ctx, book)
    await ctx.send(sender, EventAck(request_id=msg.request_id, message=reply))


@agent.on_message(CorrectEvent)
async def correct_event(ctx: Context, sender: str, msg: CorrectEvent):
    book = load(ctx)
    rewrite = None
    if config.LLM_API_KEY:
        def rewrite(old, corr):
            return config.llm([{"role": "system", "content":
                                "Apply the correction to the memory. Return only the corrected memory sentence."},
                               {"role": "user", "content": f"Memory: {old}\nCorrection: {corr}"}], max_tokens=80)
    reply = book.correct(msg.text, msg.source, rewrite)
    save(ctx, book)
    await ctx.send(sender, EventAck(request_id=msg.request_id, message=reply))


@agent.on_message(ConfirmEvent)
async def confirm_event(ctx: Context, sender: str, msg: ConfirmEvent):
    async with book_lock:
        book = load(ctx)
        reply = await offthread(book.confirm, msg.item, msg.answer)
        save(ctx, book)
    await ctx.send(sender, EventAck(request_id=msg.request_id, message=reply))


@agent.on_message(SnapshotRequest)
async def snapshot(ctx: Context, sender: str, msg: SnapshotRequest):
    book = load(ctx)
    await ctx.send(sender, Snapshot(request_id=msg.request_id, events=book.recent(), identity=book.identity))


@agent.on_message(ResetMemory)
async def reset_memory(ctx: Context, sender: str, msg: ResetMemory):
    """Demo page "Reset demo", sent by the Router. Anyone else is ignored (nobody else may wipe the memory)."""
    if sender not in ROUTERS:
        ctx.logger.warning(f"[memory] reset refused: {sender[:20]}… is not one of our Routers")
        return
    async with book_lock:
        n = len(load(ctx).events)
        save(ctx, MemoryBook())
    ctx.logger.info(f"[memory] reset by the Router ({n} events cleared)")
    await ctx.send(sender, ResetDone(request_id=msg.request_id, cleared=n))


# Standalone use from ASI:One: "remember ...", "actually ...", "summary"
async def on_chat(ctx: Context, sender: str, text: str):
    book = load(ctx)
    intent = classify(text)
    if text.lower().startswith(("summary", "daily summary")):
        out = book.daily_summary()
    elif intent == "correction":
        out = book.correct(text)
    elif intent == "question":
        out = "I store memories. Ask the Agentic Search agent to look things up, or tell me something to remember."
    else:
        out = book.log(text.removeprefix("remember").strip(" :"))
    save(ctx, book)
    return out


agent.include(chat_protocol(on_chat), publish_manifest=True)


# [local-only]
# Local-only reset for the demo page ("Start fresh"). uAgents REST endpoints only accept loopback clients
# by default, so nobody on ASI:One or Agentverse can wipe the memory.
class ResetIn(Model):
    confirm: bool = False


class ResetOut(Model):
    ok: bool
    cleared: int


@agent.on_rest_post("/reset", ResetIn, ResetOut)
async def reset(ctx: Context, req: ResetIn) -> ResetOut:
    if not req.confirm:
        return ResetOut(ok=False, cleared=0)
    n = len(load(ctx).events)
    save(ctx, MemoryBook())
    ctx.logger.info(f"[memory] reset by local demo page ({n} events cleared)")
    return ResetOut(ok=True, cleared=n)


if __name__ == "__main__":
    print("Memory Store address:", agent.address)
    agent.run()
# [/local-only]
