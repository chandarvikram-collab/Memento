"""Prints every agent's address (you need these for the submission and marketplace)."""
from shared import config
for n in config.AGENTS:
    print(f"{n:10s} {config.address(n)}")
