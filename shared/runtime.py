"""State that survives a fresh process, for local and Agentverse-hosted agents.

Hosted agents reset every module global after each message, so anything an agent must remember between
messages (pending jobs, the pending question, caches, traces) lives in ctx.storage. Values are stored as JSON
strings, which works with the local key-value store and the hosted one."""
import asyncio
import json
import time
from uuid import uuid4

from shared import config

JOB_TTL = 600  # seconds: a job nobody answered in 10 minutes is dropped


def sget(ctx, key: str, default=None):
    """Read a JSON value from agent storage (also accepts values stored as plain dicts by older versions)."""
    try:
        v = ctx.storage.get(key)
    except Exception:
        v = None
    if v is None:
        return default
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return default
    return v


def sset(ctx, key: str, value):
    ctx.storage.set(key, json.dumps(value))


# ---------- jobs: work waiting for another agent's reply, keyed by request_id ----------
def jobs_load(ctx) -> dict:
    now = time.time()
    return {k: v for k, v in sget(ctx, "jobs", {}).items() if now - v.get("t", now) < JOB_TTL}


def jobs_save(ctx, jobs: dict):
    sset(ctx, "jobs", jobs)


def job_new(ctx, rid: str = None, **kw) -> str:
    jobs = jobs_load(ctx)
    rid = rid or str(uuid4())
    kw["t"] = time.time()
    jobs[rid] = kw
    jobs_save(ctx, jobs)
    return rid


def job_get(ctx, rid: str):
    return jobs_load(ctx).get(rid)


def job_pop(ctx, rid: str):
    jobs = jobs_load(ctx)
    job = jobs.pop(rid, None)
    jobs_save(ctx, jobs)
    return job


def job_update(ctx, rid: str, **kw):
    jobs = jobs_load(ctx)
    if rid in jobs:
        jobs[rid].update(kw)
        jobs_save(ctx, jobs)


async def offthread(fn, *args):
    """Run slow blocking work (LLM calls) off the event loop locally; hosted agents just call it."""
    if config.HOSTED:
        return fn(*args)
    return await asyncio.to_thread(fn, *args)
