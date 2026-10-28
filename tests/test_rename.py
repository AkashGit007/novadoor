import importlib.util
import json
from pathlib import Path

import pytest

from backend.app.services.employee_service import rename_employee, upsert_employee

SPEC = importlib.util.spec_from_file_location("rename_employee", Path(__file__).resolve().parent.parent / "scripts" / "rename_employee.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)


def test_rename_changes_name_keeps_code_and_department(session):
    upsert_employee(session, "E002", "Old Name", "Data")
    emp = rename_employee(session, "E002", "  New Name ")
    assert (emp.employee_code, emp.name, emp.department) == ("E002", "New Name", "Data")


def test_rename_can_change_department(session):
    upsert_employee(session, "E002", "A B", "Data")
    assert rename_employee(session, "E002", "A B", "Design").department == "Design"


def test_rename_unknown_code_returns_none(session):
    assert rename_employee(session, "NOPE", "X Y") is None


def test_rename_rejects_empty_name_and_bad_code(session):
    upsert_employee(session, "E002", "A B")
    with pytest.raises(ValueError):
        rename_employee(session, "E002", "   ")
    with pytest.raises(ValueError):
        rename_employee(session, "..\\x", "Name")


def test_meta_json_updated_and_other_keys_kept(tmp_path):
    d = tmp_path / "E002"
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"code": "E002", "name": "Old", "department": "Data", "consent": True}), encoding="utf-8")
    assert script.update_enrollment_meta(tmp_path, "E002", "Priya Sharma", None)
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    assert m == {"code": "E002", "name": "Priya Sharma", "department": "Data", "consent": True}
    assert script.update_enrollment_meta(tmp_path, "E002", "Priya Sharma", "Design")
    assert json.loads((d / "meta.json").read_text(encoding="utf-8"))["department"] == "Design"


def test_meta_json_missing_folder_returns_false(tmp_path):
    assert script.update_enrollment_meta(tmp_path, "E404", "X", None) is False
