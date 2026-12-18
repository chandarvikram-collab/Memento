"""Start all 5 agents at once: python run_all.py   (Ctrl+C stops them all)"""
import subprocess, sys, time, pathlib
root = pathlib.Path(__file__).resolve().parent
names = ["memory_store", "agentic_search", "access_guard", "data_minimizer", "conversation_router"]
procs = [subprocess.Popen([sys.executable, str(root / "agents" / f"{n}.py")]) for n in names]
try:
    while all(p.poll() is None for p in procs):
        time.sleep(1)
finally:
    for p in procs:
        p.terminate()
