"""Encrypted face templates: round trip, wrong key, tampering, migration, no silent empty gallery."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from vision.recognition import EmployeeRecord, Gallery
from vision.recognition import crypto
from vision.recognition.crypto import FaceKeyError

DIM = 16
ROOT = Path(__file__).resolve().parent.parent


def vecs(seed, n=4):
    v = np.random.default_rng(seed).normal(size=(n, DIM)).astype(np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def gallery():
    g = Gallery("m1", DIM)
    g.add_employee(EmployeeRecord("E1", "Alice", "Ops"), vecs(1))
    return g


def test_roundtrip_and_no_plaintext(tmp_path):
    key = crypto.parse_key(crypto.generate_key())
    gallery().save_employee(tmp_path, "E1", key=key)
    assert (tmp_path / "E1" / "embeddings.enc").is_file()
    assert not (tmp_path / "E1" / "embeddings.npy").exists()
    raw = (tmp_path / "E1" / "embeddings.enc").read_bytes()
    assert raw.startswith(b"NDE1") and b"NUMPY" not in raw
    g2 = Gallery.load(tmp_path, "m1", DIM, key=key)
    assert g2.match(vecs(1)[0], 0.6, 0.0).employee_code == "E1"


def test_env_key_used_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("FACE_DATA_KEY", crypto.generate_key())
    gallery().save_employee(tmp_path, "E1")
    assert (tmp_path / "E1" / "embeddings.enc").is_file()
    assert Gallery.load(tmp_path, "m1", DIM).match(vecs(1)[0], 0.6, 0.0).employee_code == "E1"


def test_no_key_stays_plaintext_as_before(tmp_path):
    gallery().save_employee(tmp_path, "E1")
    assert (tmp_path / "E1" / "embeddings.npy").is_file()
    assert Gallery.load(tmp_path, "m1", DIM).match(vecs(1)[0], 0.6, 0.0).employee_code == "E1"


def test_wrong_key_is_loud(tmp_path):
    gallery().save_employee(tmp_path, "E1", key=crypto.parse_key(crypto.generate_key()))
    with pytest.raises(FaceKeyError):
        Gallery.load(tmp_path, "m1", DIM, key=crypto.parse_key(crypto.generate_key()))


def test_missing_key_for_encrypted_data_is_loud(tmp_path):
    gallery().save_employee(tmp_path, "E1", key=crypto.parse_key(crypto.generate_key()))
    with pytest.raises(FaceKeyError):
        Gallery.load(tmp_path, "m1", DIM)  # no FACE_DATA_KEY in the environment


def test_file_moved_to_other_employee_fails(tmp_path):
    key = crypto.parse_key(crypto.generate_key())
    g = gallery()
    g.save_employee(tmp_path, "E1", key=key)
    other = tmp_path / "E2"
    other.mkdir()
    (other / "embeddings.enc").write_bytes((tmp_path / "E1" / "embeddings.enc").read_bytes())
    meta = (tmp_path / "E1" / "meta.json").read_text().replace('"E1"', '"E2"')
    (other / "meta.json").write_text(meta)
    with pytest.raises(FaceKeyError):
        Gallery.load(tmp_path, "m1", DIM, key=key)


def test_tampered_file_fails(tmp_path):
    key = crypto.parse_key(crypto.generate_key())
    gallery().save_employee(tmp_path, "E1", key=key)
    p = tmp_path / "E1" / "embeddings.enc"
    b = bytearray(p.read_bytes())
    b[-1] ^= 1
    p.write_bytes(bytes(b))
    with pytest.raises(FaceKeyError):
        Gallery.load(tmp_path, "m1", DIM, key=key)


def test_no_silent_downgrade(tmp_path):
    gallery().save_employee(tmp_path, "E1", key=crypto.parse_key(crypto.generate_key()))
    with pytest.raises(FaceKeyError):
        gallery().save_employee(tmp_path, "E1", key=None)


def test_bad_key_text():
    for bad in ("abc", "!!!!", "QUJD"):
        with pytest.raises(FaceKeyError):
            crypto.parse_key(bad)


def _script():
    spec = importlib.util.spec_from_file_location("encrypt_enrollment", ROOT / "scripts" / "encrypt_enrollment.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migration_script(tmp_path, monkeypatch, capsys):
    gallery().save_employee(tmp_path, "E1")  # plain
    m = _script()
    monkeypatch.setenv("FACE_DATA_KEY", crypto.generate_key())
    assert m.main(["--dir", str(tmp_path)]) == 0  # dry run
    assert (tmp_path / "E1" / "embeddings.npy").exists() and "DRY RUN" in capsys.readouterr().out
    assert m.main(["--dir", str(tmp_path), "--yes"]) == 0
    assert not (tmp_path / "E1" / "embeddings.npy").exists() and (tmp_path / "E1" / "embeddings.enc").exists()
    assert Gallery.load(tmp_path, "m1", DIM).match(vecs(1)[0], 0.6, 0.0).employee_code == "E1"
    assert m.main(["--dir", str(tmp_path), "--yes"]) == 0  # second run: nothing to do


def test_migration_needs_key(tmp_path, capsys, monkeypatch):
    gallery().save_employee(tmp_path, "E1")
    m = _script()
    monkeypatch.setattr(m, "load_dotenv", lambda *a, **k: False)  # ignore the real .env, which holds a real key
    assert m.main(["--dir", str(tmp_path), "--yes"]) == 1
    assert (tmp_path / "E1" / "embeddings.npy").exists()


def test_make_secrets_creates_valid_face_key(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("make_secrets2", ROOT / "scripts" / "make_secrets.py")
    ms = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ms)
    monkeypatch.setattr(ms, "ROOT", tmp_path)
    assert ms.main() == 0
    line = [l for l in (tmp_path / ".env").read_text().splitlines() if l.startswith("FACE_DATA_KEY=")][0]
    assert len(crypto.parse_key(line.split("=", 1)[1])) == 32
    before = (tmp_path / ".env").read_text()
    assert ms.main() == 0
    assert (tmp_path / ".env").read_text() == before  # never overwrites an existing key
