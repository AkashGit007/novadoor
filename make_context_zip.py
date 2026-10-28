import subprocess, sys, zipfile, datetime
from pathlib import Path

root = Path.cwd()
TOP_SKIP = {"data", "models", "clips", ".venv", ".git"}
ANY_SKIP = {"node_modules", "dist", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
SKIP_EXT = {".mp4", ".mov", ".avi", ".mkv", ".onnx", ".pt", ".zip", ".pyc", ".dump", ".sql", ".npy", ".db", ".sqlite", ".jpg", ".jpeg", ".png"}

def keep(p: Path) -> bool:
    rel = p.relative_to(root)
    parts = rel.parts
    if parts[0] in TOP_SKIP:
        return False
    if any(x in ANY_SKIP or x.endswith(".egg-info") for x in parts):
        return False
    if p.name.startswith(".env") and not p.name.endswith(".example"):
        return False
    if p.suffix.lower() in SKIP_EXT:
        return False
    return True

files = sorted(p for p in root.rglob("*") if p.is_file() and keep(p))

lines = [f"NovaDoor status report, {datetime.datetime.now():%Y-%m-%d %H:%M}",
         f"Python: {sys.version.split()[0]}", ""]
ev = root / "data" / "events.jsonl"
lines.append("events.jsonl lines: " + (str(sum(1 for _ in ev.open(encoding='utf-8'))) if ev.exists() else "file not found"))
lines.append("config/door.yaml exists: " + str((root / "config" / "door.yaml").exists()))
lines.append("")
try:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True, text=True, timeout=1200)
    lines.append("PYTEST (last 25 lines):")
    lines += (r.stdout + r.stderr).strip().splitlines()[-25:]
except Exception as e:
    lines.append(f"pytest could not run: {e}")
lines += ["", "FILE TREE:"] + [p.relative_to(root).as_posix() for p in files]
report = "\n".join(lines)
(root / "STATUS_REPORT.txt").write_text(report, encoding="utf-8")

out = Path.home() / "Downloads" / f"NovaDoor_Context_{datetime.date.today()}.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, p.relative_to(root).as_posix())
    z.write(root / "STATUS_REPORT.txt", "STATUS_REPORT.txt")
print("Files:", len(files) + 1)
print("Created:", out)
