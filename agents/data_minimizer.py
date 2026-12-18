"""Data Minimizer agent: turns raw input (images, audio transcripts, long text) into the smallest
useful, privacy-safe text, and discards the raw data."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import asyncio
import json
import re

from uagents import Agent, Context

from core.minimizer import minimize
from shared import config
from shared.chat import chat_protocol
from shared.models import MinimizeRequest, MinimizeResult

agent = Agent(name="data_minimizer", seed=config.seed("minimizer"), port=config.port("minimizer"), mailbox=True,
              resolve=config.resolver())
LLM = config.llm if config.LLM_API_KEY else None


VISION_PROMPT = ("You are the eyes of a memory aid for someone with short-term memory loss. "
                 "Describe this camera frame in ONE short factual sentence: what the person is doing and what happens "
                 "to any ID card, wallet, keys, phone, pills or glasses (e.g. 'puts ID card into back pocket'). "
                 "No names, never read numbers or text from documents or screens.\n"
                 "Then on a second line write 'Visible: ' and a comma-separated list of the items from this list that "
                 "are clearly visible right now: id card, wallet, keys, phone, pills, glasses. Write 'Visible: none' "
                 "if none are.")


def vision(image_url: str):
    if not config.vision_ready():
        return None
    return config.llm([{"role": "user", "content": [
        {"type": "text", "text": VISION_PROMPT},
        {"type": "image_url", "image_url": {"url": image_url, "detail": "low"}}]}],
        model=config.VISION_MODEL, max_tokens=120, api_key=config.VISION_API_KEY, base_url=config.VISION_BASE_URL)


@agent.on_message(MinimizeRequest)
async def on_minimize(ctx: Context, sender: str, msg: MinimizeRequest):
    # the vision call is slow and blocking: run it off the event loop so the agent stays responsive
    r = await asyncio.to_thread(minimize, msg.text, msg.image_url, msg.detail, LLM, vision)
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

if __name__ == "__main__":
    print("Data Minimizer address:", agent.address)
    agent.run()
