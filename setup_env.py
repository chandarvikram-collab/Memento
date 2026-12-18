"""Creates .env with 5 strong random agent seeds (only if .env doesn't exist yet)."""
import pathlib, secrets
root = pathlib.Path(__file__).resolve().parent
env = root / ".env"
if env.exists():
    print(".env already exists, keeping your seeds.")
else:
    text = (root / ".env.example").read_text()
    lines = []
    for line in text.splitlines():
        if line.split("=")[0].endswith("_SEED"):
            line = line.split("=")[0] + "=memento-" + secrets.token_hex(24)
        lines.append(line)
    env.write_text("\n".join(lines) + "\n")
    print("Created .env with random seeds. Keep this file private.")
