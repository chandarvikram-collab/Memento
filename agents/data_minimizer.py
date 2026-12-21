"""Data Minimizer agent: turns raw input (images, audio transcripts, long text) into the smallest
useful, privacy-safe text, and discards the raw data."""
# [local-only]
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
# [/local-only]
import json
import re

from uagents import Agent, Context

from core.minimizer import minimize
from shared import config
from shared.chat import chat_protocol
from shared.models import MinimizeRequest, MinimizeResult
from shared.runtime import offthread

# [local-only]
agent = Agent(name="data_minimizer", seed=config.seed("minimizer"), port=config.port("minimizer"), mailbox=True,
              resolve=config.resolver())
# [/local-only]
LLM = config.llm if config.LLM_API_KEY else None


VISION_PROMPT = """You are the eyes of a memory aid for someone with short-term memory loss.
Look at this single camera frame and reply with ONLY this JSON object:
{"caption": "<one short factual sentence: what the person is doing, and what happens to any ID card, keys, wallet, phone, pills or glasses>",
 "objects": ["<notable objects in view>"],
 "watch_items": [{"item": "ID|keys|wallet|phone|pills|glasses", "state": "in_hand|visible|put_away|out_of_view", "location": "<where it is or was put, e.g. back pocket, table; null if unknown>"}],
 "containment": [{"item": "ID", "container": "wallet|bag", "relation": "in|out"}]}
Rules: list a watch item only if it is in this frame or you can see it being put away. "put_away" = being put into a
pocket/bag/drawer in this frame. A driver's license, ID card, bank card or badge is "ID". An open wallet showing a
card counts as both the wallet and the ID being visible. Use "containment" only when you can see a card being put
into ("in") or taken out of ("out") a wallet or bag, or a card sitting inside an open wallet ("in"); otherwise [].
Use the exact item names given. No names of people. Never read out numbers or text from cards, documents or screens.
If unsure, leave it out."""


def vision(image_url: str):
    """Real vision model only (VISION_MODEL + key in .env). Returns its JSON text, or None."""
    if not config.vision_ready():
        return None
    return config.llm([{"role": "user", "content": [
        {"type": "text", "text": VISION_PROMPT},
        {"type": "image_url", "image_url": {"url": image_url, "detail": "low"}}]}],
        model=config.VISION_MODEL, max_tokens=220, api_key=config.VISION_API_KEY, base_url=config.VISION_BASE_URL,
        temperature=0, json_mode=True)


@agent.on_message(MinimizeRequest)
async def on_minimize(ctx: Context, sender: str, msg: MinimizeRequest):
    # the vision call is slow and blocking: run it off the event loop so the agent stays responsive
    r = await offthread(minimize, msg.text, msg.image_url, msg.detail, LLM, vision)
    ctx.logger.info(f"[minimizer] {r['report']}")
    await ctx.send(sender, MinimizeResult(request_id=msg.request_id, **r))


async def on_chat(ctx: Context, sender: str, text: str):
    url = re.search(r"(https?://\S+\.(?:png|jpe?g|webp)\S*|data:image/\S+)", text)
    detail = "minimal" if "minimal" in text.lower() else "detailed" if "detailed" in text.lower() else "standard"
    body = re.sub(r"^\s*(\[scene\]|scene:|minimize:?)\s*", "", text, flags=re.I)
    r = minimize(None if url else body, url.group(1) if url else None, detail, LLM, vision)
    return (f"{r['summary']}\n\n```json\n{json.dumps(r['structured'], indent=2)}\n```\n"
            + (f"Object events: {r['object_events']}\n" if r["object_events"] else "")
            + f"\n{r['report']}")


agent.include(chat_protocol(on_chat), publish_manifest=True)

# [local-only]
if __name__ == "__main__":
    print("Data Minimizer address:", agent.address)
    agent.run()
# [/local-only]
