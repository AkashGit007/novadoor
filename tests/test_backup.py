import importlib.util
from datetime import datetime
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("backup_db", Path(__file__).resolve().parent.parent / "scripts" / "backup_db.py")
bk = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bk)


def _make(d: Path, name: str, content: bytes = b"PGDMPxxxx") -> Path:
    p = d / name
    p.write_bytes(content)
    return p


def test_backup_name_is_sortable():
    a = bk.backup_name(datetime(2026, 10, 19, 18, 0, 0))
    b = bk.backup_name(datetime(2026, 10, 20, 9, 5, 1))
    assert a == "novadoor_20261019_180000.dump" and a < b


def test_is_valid_dump(tmp_path):
    assert bk.is_valid_dump(_make(tmp_path, "ok.dump"))
    assert not bk.is_valid_dump(_make(tmp_path, "bad.dump", b"hello"))
    assert not bk.is_valid_dump(_make(tmp_path, "empty.dump", b""))
    assert not bk.is_valid_dump(tmp_path / "missing.dump")


def test_list_backups_newest_first_and_missing_dir(tmp_path):
    for n in ("novadoor_20261017_010101.dump", "novadoor_20261019_010101.dump", "novadoor_20261018_010101.dump"):
        _make(tmp_path, n)
    _make(tmp_path, "notes.txt")
    assert [p.name[9:17] for p in bk.list_backups(tmp_path)] == ["20261019", "20261018", "20261017"]
    assert bk.list_backups(tmp_path / "nope") == []


def test_prune_keeps_newest_and_never_touches_safety_backups(tmp_path):
    for d in range(10, 16):
        _make(tmp_path, f"novadoor_202610{d}_000000.dump")
    safety = _make(tmp_path, "novadoor_before_restore_20261001_000000.dump")
    gone = bk.prune(tmp_path, keep=3)
    left = sorted(p.name for p in tmp_path.glob("*.dump"))
    assert len(gone) == 3 and safety.exists()
    assert [n for n in left if n.startswith("novadoor_2026")] == [f"novadoor_202610{d}_000000.dump" for d in (13, 14, 15)]


def test_prune_never_deletes_everything(tmp_path):
    _make(tmp_path, "novadoor_20261010_000000.dump")
    _make(tmp_path, "novadoor_20261011_000000.dump")
    bk.prune(tmp_path, keep=0)
    assert len(bk.list_backups(tmp_path)) == 1
