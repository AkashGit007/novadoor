import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("make_secrets", Path(__file__).resolve().parent.parent / "scripts" / "make_secrets.py")
ms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ms)


def test_set_key_adds_missing_key():
    lines, changed = ms.set_key(["A=1"], "JWT_SECRET", "x" * 40)
    assert changed and lines[-1] == "JWT_SECRET=" + "x" * 40


def test_set_key_fills_an_empty_value():
    lines, changed = ms.set_key(["JWT_SECRET=", "B=2"], "JWT_SECRET", "y" * 40)
    assert changed and lines[0] == "JWT_SECRET=" + "y" * 40 and lines[1] == "B=2"


def test_set_key_never_overwrites_a_strong_secret():
    lines, changed = ms.set_key(["JWT_SECRET=" + "k" * 40], "JWT_SECRET", "new" * 20)
    assert not changed and lines == ["JWT_SECRET=" + "k" * 40]


def test_set_key_replaces_a_weak_secret_and_ignores_comments():
    lines, changed = ms.set_key(["# JWT_SECRET=old", "JWT_SECRET=weak"], "JWT_SECRET", "z" * 40)
    assert changed and lines[0] == "# JWT_SECRET=old" and lines[1] == "JWT_SECRET=" + "z" * 40
