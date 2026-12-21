"""Start the Memento agents: python run_all.py   (Ctrl+C stops them all)
DEMO_TARGET=local (default): all 5 agents. DEMO_TARGET=hosted: only the Conversation Router (the demo page needs
it); Memory Store, Agentic Search, Access Guard and Data Minimizer are the hosted agents on Agentverse."""
import subprocess, sys, time, pathlib
root = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(root))
from shared import config

names = ["memory_store", "agentic_search", "access_guard", "data_minimizer", "conversation_router"]
if config.DEMO_TARGET == "hosted":
    names = ["conversation_router"]
    print("DEMO_TARGET=hosted: starting only the local Conversation Router; the other 4 agents are hosted on Agentverse.")
else:
    print("DEMO_TARGET=local: starting all 5 agents on this machine.")
procs = [subprocess.Popen([sys.executable, str(root / "agents" / f"{n}.py")]) for n in names]
try:
    while all(p.poll() is None for p in procs):
        time.sleep(1)
finally:
    for p in procs:
        p.terminate()
