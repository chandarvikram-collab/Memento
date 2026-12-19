"""Memento demo page server: http://localhost:3000
Serves demo/index.html and forwards /api/chat and /api/scene to the Conversation Router's
local REST endpoint (POST http://127.0.0.1:8001/chat), so the page talks to the real, live agents.
Start the agents first (start_agents.bat), then: python demo/server.py"""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import os

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from shared import config

ROUTER = f"http://127.0.0.1:{config.port('router')}/chat"
HERE = pathlib.Path(__file__).resolve().parent
MAX_IMAGE = 400_000   # bytes of data URL; bigger images go to the text fallback
FALLBACK_SCENE = "[scene] I'm holding my ID card, then I slip it into my back pocket; ID no longer visible"

app = FastAPI(title="Memento demo")


class ChatIn(BaseModel):
    text: str = ""
    role: str = "user"
    answer_to: str | None = None  # id of the question the page is showing


class SceneIn(BaseModel):
    image: str | None = None   # data:image/jpeg;base64,...
    text: str | None = None    # fallback scene description
    watch: str | None = None   # watch-mode session id (live camera frame)


async def router(payload: dict) -> JSONResponse:
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(ROUTER, json=payload)
        r.raise_for_status()
        return JSONResponse(r.json())
    except Exception as e:
        return JSONResponse({"reply": "I can't reach my memory right now. Are the agents running "
                                      "(start_agents.bat)?", "error": str(e), "trace": [], "steps": []},
                            status_code=502)


@app.get("/")
def index():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/config")
def cfg():
    return {"vision": config.vision_ready(), "vision_model": config.VISION_MODEL or None, "fallback_scene": FALLBACK_SCENE,
            "agents": {n: config.address(n) for n in config.AGENTS},
            "bought": [{"key": k, "name": b["name"], "seller": b["seller"], "address": b["address"], "does": b["does"]}
                       for k, b in config.BOUGHT.items()]}


@app.post("/api/chat")
async def chat(req: ChatIn):
    return await router({"text": req.text, "role": req.role, "answer_to": req.answer_to})


@app.post("/api/reset")
async def reset():
    """Start fresh: clear Memento's memory (Memory Store) and the router's pending question + answer cache."""
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            m = await c.post(f"http://127.0.0.1:{config.port('memory')}/reset", json={"confirm": True})
            await c.post(f"http://127.0.0.1:{config.port('router')}/reset", json={})
        return {"ok": True, "cleared": m.json().get("cleared", 0)}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=502)


@app.post("/api/scene")
async def scene(req: SceneIn):
    if req.image:
        if len(req.image) > MAX_IMAGE:
            return JSONResponse({"fallback": True, "reason": f"image too big ({len(req.image) // 1000} KB)",
                                 "fallback_scene": FALLBACK_SCENE})
        res = await router({"image": req.image, "watch": req.watch})
        if not config.vision_ready() and not req.watch:  # the minimizer can't see: let the user describe it
            import json
            data = json.loads(res.body)
            data.update(fallback=True, reason="no vision model set in .env", fallback_scene=FALLBACK_SCENE)
            return JSONResponse(data, status_code=res.status_code)
        return res
    text = (req.text or FALLBACK_SCENE).strip()
    if not text.lower().startswith(("[scene]", "scene:")):
        text = "[scene] " + text
    return await router({"text": text})


if __name__ == "__main__":
    port = int(os.getenv("DEMO_PORT", "3000"))
    print(f"Memento demo: http://localhost:{port}   (agents must be running: start_agents.bat)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
