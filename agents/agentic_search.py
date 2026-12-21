"""Agentic Search agent: decomposes questions and searches the Memory Store step by step."""
# [local-only]
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
# [/local-only]
from uagents import Agent, Context

from core.memory import MemoryBook
from core.search import answer
from shared import config
from shared.chat import chat_protocol, make_reply
from shared.models import SearchAnswer, SearchQuery, Snapshot, SnapshotRequest
from shared.runtime import job_new, job_pop, offthread

# [local-only]
agent = Agent(name="agentic_search", seed=config.seed("search"), port=config.port("search"), mailbox=True,
              resolve=config.resolver())
# [/local-only]
MEMORY = config.address("memory")
LLM = config.llm if config.LLM_API_KEY else None

# Pending snapshot requests are jobs in ctx.storage (hosted agents reset globals after every message):
# request_id -> {"kind": "agent"|"chat", "reply_to", "question", "orig"}


@agent.on_message(SearchQuery)
async def on_query(ctx: Context, sender: str, msg: SearchQuery):
    rid = job_new(ctx, kind="agent", reply_to=sender, question=msg.question, orig=msg.request_id)
    await ctx.send(MEMORY, SnapshotRequest(request_id=rid))


@agent.on_message(Snapshot)
async def on_snapshot(ctx: Context, sender: str, msg: Snapshot):
    job = job_pop(ctx, msg.request_id)
    if not job:
        return
    kind, reply_to, question, orig_id = job["kind"], job["reply_to"], job["question"], job["orig"]
    book = MemoryBook({"events": msg.events, "identity": msg.identity})
    r = await offthread(answer, book, question, LLM, config.parse_json)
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
    rid = job_new(ctx, kind="chat", reply_to=sender, question=text, orig="")
    await ctx.send(MEMORY, SnapshotRequest(request_id=rid))
    return None  # reply is sent when the snapshot arrives


agent.include(chat_protocol(on_chat), publish_manifest=True)

# [local-only]
if __name__ == "__main__":
    print("Agentic Search address:", agent.address)
    agent.run()
# [/local-only]
