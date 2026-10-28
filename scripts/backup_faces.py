"""Back up and restore the enrolled face data (data/enrollment/, the ENCRYPTED templates + names).

    python scripts/backup_faces.py                        # new backup in data/backups/, keeps the newest 14
    python scripts/backup_faces.py --list
    python scripts/backup_faces.py --restore data/backups/faces_20261022_030000.zip --yes

scripts/backup_db.py does NOT cover this folder: this script does. The backup is only useful together with the key:
FACE_DATA_KEY in .env is NOT inside the backup (on purpose). Keep a separate copy of the key in a password manager.
If any template is still unencrypted, the backup is REFUSED (run scripts/encrypt_enrollment.py --yes first), so a
backup never becomes a plaintext copy of biometric data. Copy backups to ANOTHER disk too.
Restore puts the old folder aside as data/enrollment_before_restore_<time> (delete it yourself once all is well).
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

PREFIX, SUFFIX = "faces_", ".zip"
REGULAR = re.compile(r"^faces_\d{8}_\d{6}\.zip$")
TOP = "enrollment"


def backup_name(now: datetime) -> str:
    return f"{PREFIX}{now:%Y%m%d_%H%M%S}{SUFFIX}"


def plaintext_templates(src: Path) -> list[str]:
    return sorted(p.parent.name for p in src.glob("*/embeddings.npy"))


def list_backups(directory: Path) -> list[Path]:
    if not Path(directory).is_dir():
        return []
    return sorted((p for p in Path(directory).glob(f"{PREFIX}*{SUFFIX}")), key=lambda p: p.stem[-15:], reverse=True)


def prune(directory: Path, keep: int) -> list[Path]:
    regular = [p for p in list_backups(directory) if REGULAR.match(p.name)]
    doomed = regular[max(keep, 1):]
    for p in doomed:
        p.unlink()
    return doomed


def is_valid_backup(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            return z.testzip() is None and bool(names) and all(n.startswith(TOP + "/") and ".." not in n.split("/") for n in names)
    except (OSError, zipfile.BadZipFile):
        return False


def run_backup(src: Path, out_dir: Path, allow_plaintext: bool = False) -> Path:
    if not src.is_dir() or not any(p.is_dir() for p in src.iterdir()):
        raise RuntimeError(f"No enrolled faces found in {src}: nothing to back up.")
    plain = plaintext_templates(src)
    if plain and not allow_plaintext:
        raise RuntimeError(f"Refused: {len(plain)} employee(s) are still stored UNENCRYPTED ({', '.join(plain[:5])}"
                           f"{'...' if len(plain) > 5 else ''}). Run: python scripts/encrypt_enrollment.py --yes")
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / backup_name(datetime.now())
    partial = final.with_suffix(".partial")
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(src.rglob("*")):
                if f.is_file():
                    z.write(f, f"{TOP}/{f.relative_to(src).as_posix()}")
        if not is_valid_backup(partial):
            raise RuntimeError("Backup file failed its check")
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    return final


def run_restore(zip_path: Path, dest: Path) -> Path | None:
    """Extract to a temp folder first, check it, then swap. Returns the folder the old data was moved to (or None)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="enroll_restore_", dir=dest.parent))
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        extracted = tmp / TOP
        if not extracted.is_dir():
            raise RuntimeError("The backup does not contain an enrollment folder")
        aside = None
        if dest.exists():
            aside = dest.with_name(f"{dest.name}_before_restore_{datetime.now():%Y%m%d_%H%M%S}")
            dest.rename(aside)
        shutil.move(str(extracted), str(dest))
        return aside
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="data/enrollment")
    ap.add_argument("--out-dir", default="data/backups")
    ap.add_argument("--keep", type=int, default=14)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore", metavar="FILE")
    ap.add_argument("--yes", action="store_true", help="required for --restore")
    ap.add_argument("--allow-plaintext", action="store_true", help="back up even if some templates are unencrypted (not recommended)")
    args = ap.parse_args(argv)
    src, out = Path(args.src), Path(args.out_dir)

    if args.list:
        found = list_backups(out)
        for p in found:
            print(f"{p.name:<35}{p.stat().st_size / 1024:>10.0f} KB")
        if not found:
            print(f"No face backups in {out}")
        return 0
    try:
        if args.restore:
            z = Path(args.restore)
            if not z.is_file() or not is_valid_backup(z):
                print(f"Not a valid face backup: {z}")
                return 1
            if not args.yes:
                print("Restore REPLACES the current enrolled faces with this backup. Add --yes to go ahead.")
                return 1
            aside = run_restore(z, src)
            print(f"Restored from {z}." + (f" The previous folder was kept as {aside}: delete it when all is well." if aside else ""))
            print("Needs the same FACE_DATA_KEY that was in use when the backup was made.")
            return 0
        path = run_backup(src, out, args.allow_plaintext)
        gone = prune(out, args.keep)
        print(f"Face backup saved: {path} ({path.stat().st_size / 1024:.0f} KB)" + (f"; removed {len(gone)} old backup(s)" if gone else ""))
        print("It is useless without FACE_DATA_KEY (not included). Copy it to another disk too.")
        return 0
    except RuntimeError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
