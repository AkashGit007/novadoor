"""Encrypt the face templates already enrolled (data/enrollment/<CODE>/embeddings.npy -> embeddings.enc).

    python scripts/make_secrets.py                       # once: creates FACE_DATA_KEY in .env (keep a copy of it safely)
    python scripts/encrypt_enrollment.py                 # DRY RUN: only reports what it would do
    python scripts/encrypt_enrollment.py --yes           # encrypts, checks each file by decrypting it, then removes the plain .npy

Make a copy of data/enrollment first if you want a safety net. New enrolments are encrypted automatically once the key is set.
Note: if the project folder is synced by OneDrive, older plain versions may still exist in OneDrive's version history / recycle bin.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from vision.recognition import crypto  # noqa: E402


def wipe(path: Path) -> None:
    """Best effort: overwrite with zeros, then delete (SSDs and cloud sync may keep old copies)."""
    try:
        size = path.stat().st_size
        with path.open("r+b") as f:
            f.write(b"\0" * size)
            f.flush()
    finally:
        path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="data/enrollment")
    ap.add_argument("--yes", action="store_true", help="really encrypt (without it nothing is changed)")
    args = ap.parse_args(argv)

    try:
        key = crypto.key_from_env()
    except crypto.FaceKeyError as e:
        print(e)
        return 1
    if key is None:
        print(f"{crypto.ENV_NAME} is not set in .env. Run: python scripts/make_secrets.py   (then run this again)")
        return 1
    root = Path(args.dir)
    if not root.is_dir():
        print(f"Folder not found: {root}")
        return 1

    todo, done, failed = 0, 0, 0
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        npy, enc = d / "embeddings.npy", d / "embeddings.enc"
        if not npy.is_file():
            continue
        todo += 1
        if not args.yes:
            print(f"would encrypt {d.name}")
            continue
        try:
            arr = np.load(npy, allow_pickle=False)
            tmp = d / "embeddings.enc.tmp"
            tmp.write_bytes(crypto.encrypt_array(arr, key, d.name))
            if not np.array_equal(crypto.decrypt_array(tmp.read_bytes(), key, d.name), arr.astype(np.float32)):
                raise ValueError("verification failed")
            tmp.replace(enc)
            wipe(npy)
            done += 1
            print(f"encrypted {d.name}")
        except Exception as e:  # keep the plain file: nothing is lost on a failure
            failed += 1
            print(f"FAILED {d.name}: {e} (plain file kept)")
    if not todo:
        print("Nothing to do: no plain templates found.")
    elif args.yes:
        print(f"Encrypted {done}, failed {failed}. Keep a safe copy of {crypto.ENV_NAME} (without it everybody must be enrolled again).")
    else:
        print(f"DRY RUN: {todo} employee(s) would be encrypted. Nothing was changed. Add --yes to do it.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
