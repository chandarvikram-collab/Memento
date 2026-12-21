"""Access Guard agent: permissions, consent, redaction and audit log for sensitive data."""
# [local-only]
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
# [/local-only]
import re

from uagents import Agent, Context

from core.guard import Guard, redact
from shared import config
from shared.chat import chat_protocol
from shared.models import AccessCheck, AccessDecision
from shared.runtime import sget, sset

# [local-only]
agent = Agent(name="access_guard", seed=config.seed("guard"), port=config.port("guard"), mailbox=True,
              resolve=config.resolver())
# [/local-only]


def load(ctx):
    return Guard(sget(ctx, "guard"))


def save(ctx, g):
    sset(ctx, "guard", g.to_dict())


@agent.on_message(AccessCheck)
async def on_check(ctx: Context, sender: str, msg: AccessCheck):
    g = load(ctx)
    d = g.check(msg.requester, msg.data_type, msg.text)
    save(ctx, g)
    await ctx.send(sender, AccessDecision(request_id=msg.request_id, **d))


HELP = ("Access Guard commands:\n"
        "• redact: <text> — mask emails, phones, IDs, card numbers, addresses\n"
        "• check <role> <data_type> — e.g. check friend pills\n"
        "• allow <role> <type1,type2> — set what a role can see\n"
        "• consent caregiver on|off\n"
        "• audit — recent access log")


async def on_chat(ctx: Context, sender: str, text: str):
    g = load(ctx)
    t = text.strip()
    if m := re.match(r"redact:?\s*(.+)", t, re.I | re.S):
        clean, n = redact(m.group(1))
        return f"{clean}\n\n({n} item(s) masked)"
    if m := re.match(r"check (\w+) (\w+)", t, re.I):
        d = g.check(m.group(1), m.group(2)); save(ctx, g)
        return ("Allowed: " if d["allowed"] else "Denied: ") + d["reason"]
    if m := re.match(r"allow (\w+) ([\w,]+)", t, re.I):
        g.set_role(m.group(1), m.group(2).split(",")); save(ctx, g)
        return f"{m.group(1)} can now see: {m.group(2)}"
    if m := re.match(r"consent caregiver (on|off)", t, re.I):
        g.consent["share_with_caregiver"] = m.group(1).lower() == "on"; save(ctx, g)
        return f"Caregiver sharing is {m.group(1).lower()}."
    if t.lower().startswith("audit"):
        return g.audit_text()
    return HELP


agent.include(chat_protocol(on_chat), publish_manifest=True)

# [local-only]
if __name__ == "__main__":
    print("Access Guard address:", agent.address)
    agent.run()
# [/local-only]
