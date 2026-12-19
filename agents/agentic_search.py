"""Agentic Search agent: decomposes questions and searches the Memory Store step by step."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from uuid import uuid4

import asyncio

from uagents import Agent, Context

from core.memory import MemoryBook
from core.search import answer
from shared import config
from shared.chat import chat_protocol, make_reply
from shared.models import SearchAnswer, SearchQuery, Snapshot, SnapshotRequest

agent = Agent(name="agentic_search", seed=config.seed("search"), port=config.port("search"), mailbox=True,
              resolve=config.resolver())
MEMORY = config.address("memory")
LLM = config.llm if config.LLM_API_KEY else None

pending = {}  # request_id -> (kind, reply_to, question, original_request_id)


@agent.on_message(SearchQuery)
async def on_query(ctx: Context, sender: str, msg: SearchQuery):
    rid = str(uuid4())
    pending[rid] = ("agent", sender, msg.question, msg.request_id)
    await ctx.send(MEMORY, SnapshotRequest(request_id=rid))


@agent.on_message(Snapshot)
async def on_snapshot(ctx: Context, sender: str, msg: Snapshot):
    job = pending.pop(msg.request_id, None)
    if not job:
        return
    kind, reply_to, question, orig_id = job
    book = MemoryBook({"events": msg.events, "identity": msg.identity})
    r = await asyncio.to_thread(answer, book, question, LLM, config.parse_json)
    for s in r["steps"]:
        ctx.logger.info(f"[search] {s}")
    if kind == "agent":
        await ctx.send(reply_to, SearchAnswer(request_id=orig_id, answer=r["answer"], steps=r["steps"],
                                              confidence=r["confidence"],
                                              needs_clarification=r["needs_clarification"]))
    else:  # direct chat from ASI:One: show the reasoning steps too
        steps = "\n".join(f"• {s}" for s in r["steps"])
        await ctx.send(reply_to, make_reply(f"{r['answer']}\n\nSearch steps:\n{steps}"))


async def on_chat(ctx: Context, sender: str, text: str):
    rid = str(uuid4())
    pending[rid] = ("chat", sender, text, rid)
    await ctx.send(MEMORY, SnapshotRequest(request_id=rid))
    return None  # reply is sent when the snapshot arrives


agent.include(chat_protocol(on_chat), publish_manifest=True)

if __name__ == "__main__":
    print("Agentic Search address:", agent.address)
    agent.run()
