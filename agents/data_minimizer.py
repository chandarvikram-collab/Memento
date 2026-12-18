"""Data Minimizer agent: turns raw input (images, audio transcripts, long text) into the smallest
useful, privacy-safe text, and discards the raw data."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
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


def vision(image_url: str):
    if not (config.LLM_API_KEY and config.VISION_MODEL):
        return None
    return config.llm([{"role": "user", "content": [
        {"type": "text", "text": "Describe this scene in one or two factual sentences: place, people (no names), "
                                 "objects, and what happens to any ID, wallet, keys, phone, pills or glasses "
                                 "(e.g. 'puts ID card into back pocket'). Never read out numbers from documents."},
        {"type": "image_url", "image_url": {"url": image_url}}]}], model=config.VISION_MODEL, max_tokens=120)


@agent.on_message(MinimizeRequest)
async def on_minimize(ctx: Context, sender: str, msg: MinimizeRequest):
    r = minimize(msg.text, msg.image_url, msg.detail, LLM, vision)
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
