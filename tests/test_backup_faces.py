import importlib.util
import zipfile
from pathlib import Path

import numpy as np
import pytest

from vision.recognition import EmployeeRecord, Gallery, crypto

SPEC = importlib.util.spec_from_file_location("backup_faces", Path(__file__).resolve().parent.parent / "scripts" / "backup_faces.py")
bf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bf)
DIM = 16


def enroll(root: Path, code: str, key):
    v = np.random.default_rng(abs(hash(code)) % 1000).normal(size=(3, DIM)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    g = Gallery("m1", DIM)
    g.add_employee(EmployeeRecord(code, code), v)
    g.save_employee(root, code, key=key)
    return v


def test_backup_and_restore_roundtrip(tmp_path):
    key = crypto.parse_key(crypto.generate_key())
    src = tmp_path / "enrollment"
    v = enroll(src, "E1", key)
    z = bf.run_backup(src, tmp_path / "backups")
    assert bf.is_valid_backup(z) and z.name.startswith("faces_")
    # lose the data, restore it
    import shutil
    shutil.rmtree(src)
    assert bf.run_restore(z, src) is None
    assert Gallery.load(src, "m1", DIM, key=key).match(v[0], 0.6, 0.0).employee_code == "E1"


def test_restore_keeps_old_folder_aside(tmp_path):
    key = crypto.parse_key(crypto.generate_key())
    src = tmp_path / "enrollment"
    enroll(src, "E1", key)
    z = bf.run_backup(src, tmp_path / "b")
    enroll(src, "E2", key)
    aside = bf.run_restore(z, src)
    assert aside and (aside / "E2").is_dir() and not (src / "E2").exists() and (src / "E1").is_dir()


def test_plaintext_refused_unless_allowed(tmp_path):
    src = tmp_path / "enrollment"
    enroll(src, "E1", None)
    with pytest.raises(RuntimeError, match="UNENCRYPTED"):
        bf.run_backup(src, tmp_path / "b")
    assert not list((tmp_path / "b").glob("*")) if (tmp_path / "b").exists() else True
    assert bf.run_backup(src, tmp_path / "b", allow_plaintext=True).exists()


def test_nothing_to_back_up(tmp_path):
    with pytest.raises(RuntimeError, match="nothing to back up"):
        bf.run_backup(tmp_path / "missing", tmp_path / "b")


def test_prune_keeps_newest(tmp_path):
    for d in range(10, 16):
        (tmp_path / f"faces_202610{d}_000000.zip").write_bytes(b"x")
    gone = bf.prune(tmp_path, 3)
    assert len(gone) == 3 and sorted(p.name[6:14] for p in bf.list_backups(tmp_path)) == ["20261013", "20261014", "20261015"]


def test_invalid_and_unsafe_zip_rejected(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    assert not bf.is_valid_backup(bad)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("enrollment/../../x.txt", "x")
    assert not bf.is_valid_backup(evil)
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("somewhere/a.txt", "x")
    assert not bf.is_valid_backup(other)


def test_cli_restore_needs_yes(tmp_path, capsys):
    key = crypto.parse_key(crypto.generate_key())
    src = tmp_path / "enrollment"
    enroll(src, "E1", key)
    z = bf.run_backup(src, tmp_path / "b")
    assert bf.main(["--src", str(src), "--restore", str(z)]) == 1
    assert bf.main(["--src", str(src), "--restore", str(z), "--yes"]) == 0
