"""Back up and restore the attendance database (PostgreSQL running in Docker as 'novadoor-db').

    python scripts/backup_db.py                         # new backup in data/backups/, keeps the newest 14
    python scripts/backup_db.py --list                  # show existing backups
    python scripts/backup_db.py --restore data/backups/novadoor_20261019_180000.dump --yes

A backup holds all attendance data and logins (names, times, password hashes). It does NOT hold face data
(use scripts/backup_faces.py for data/enrollment/). Keep backups private and copy them to ANOTHER disk or computer too: a backup on the
same disk does not help if the disk fails. Restore replaces everything in the database with the backup
(a safety backup of the current data is made first).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PREFIX, SUFFIX, MAGIC = "novadoor_", ".dump", b"PGDMP"   # pg_dump -Fc files start with PGDMP
REGULAR = re.compile(r"^novadoor_\d{8}_\d{6}\.dump$")   # safety backups (novadoor_before_restore_...) do not match


def backup_name(now: datetime, prefix: str = PREFIX) -> str:
    return f"{prefix}{now:%Y%m%d_%H%M%S}{SUFFIX}"


def is_valid_dump(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def list_backups(directory: Path) -> list[Path]:
    """Newest first. Safety backups made before a restore are included."""
    if not Path(directory).is_dir():
        return []
    return sorted(Path(directory).glob(f"*{SUFFIX}"), key=lambda p: p.stem[-15:], reverse=True)   # by the timestamp in the name


def prune(directory: Path, keep: int) -> list[Path]:
    """Delete regular backups beyond the newest `keep`. Returns what was deleted. Safety backups are never pruned."""
    regular = [p for p in list_backups(directory) if REGULAR.match(p.name)]
    doomed = regular[max(keep, 1):]
    for p in doomed:
        p.unlink()
    return doomed


def _docker(container: str, *args: str, stdin=None, stdout=None) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", *(["-i"] if stdin else []), container, *args],
                          stdin=stdin, stdout=stdout, stderr=subprocess.PIPE)


def run_backup(container: str, user: str, db: str, out_dir: Path, prefix: str = PREFIX) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / backup_name(datetime.now(), prefix)
    partial = final.with_suffix(".partial")
    try:
        with open(partial, "wb") as f:
            res = _docker(container, "pg_dump", "-U", user, "-d", db, "-Fc", stdout=f)
    except FileNotFoundError:
        partial.unlink(missing_ok=True)
        raise RuntimeError("Docker was not found. Start Docker Desktop (Windows) or install Docker.") from None
    if res.returncode != 0 or not is_valid_dump(partial):
        err = res.stderr.decode(errors="replace").strip()[-300:]
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Backup failed. Is the database running (docker ps)? {err}")
    partial.replace(final)
    return final


def run_restore(container: str, user: str, db: str, dump: Path) -> None:
    with open(dump, "rb") as f:
        res = _docker(container, "pg_restore", "-U", user, "-d", db, "--clean", "--if-exists", "--no-owner",
                      stdin=f, stdout=subprocess.DEVNULL)
    if res.returncode != 0:
        raise RuntimeError("Restore reported problems: " + res.stderr.decode(errors="replace").strip()[-400:])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default="data/backups")
    ap.add_argument("--keep", type=int, default=14, help="how many regular backups to keep (default 14)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore", metavar="FILE")
    ap.add_argument("--yes", action="store_true", help="required for --restore")
    ap.add_argument("--container", default="novadoor-db")
    ap.add_argument("--user", default="attendance")
    ap.add_argument("--db", default="attendance")
    args = ap.parse_args()
    out = Path(args.out_dir)

    if args.list:
        found = list_backups(out)
        for p in found:
            print(f"{p.name:<45}{p.stat().st_size / 1024:>10.0f} KB")
        if not found:
            print(f"No backups in {out}")
        return 0

    try:
        if args.restore:
            dump = Path(args.restore)
            if not dump.is_file() or not is_valid_dump(dump):
                print(f"Not a valid backup file: {dump}")
                return 1
            if not args.yes:
                print("Restore REPLACES all current data with this backup. Add --yes to go ahead.")
                return 1
            safety = run_backup(args.container, args.user, args.db, out, prefix="novadoor_before_restore_")
            print(f"Safety backup of the current data: {safety}")
            run_restore(args.container, args.user, args.db, dump)
            print(f"Restored from {dump}. Restart the backend if it is running.")
            return 0
        path = run_backup(args.container, args.user, args.db, out)
        gone = prune(out, args.keep)
        print(f"Backup saved: {path} ({path.stat().st_size / 1024:.0f} KB)" + (f"; removed {len(gone)} old backup(s)" if gone else ""))
        print("Also copy it to another disk or computer.")
        return 0
    except RuntimeError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
