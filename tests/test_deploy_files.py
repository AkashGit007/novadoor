"""The scheduled-purge files must exist and call the purge script with a real retention and --yes."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_pi_purge_units():
    svc = (ROOT / "deploy/pi/novadoor-purge.service").read_text(encoding="utf-8")
    timer = (ROOT / "deploy/pi/novadoor-purge.timer").read_text(encoding="utf-8")
    assert "scripts/purge_visitors.py --days 90 --yes" in svc
    assert "Type=oneshot" in svc and "__DIR__" in svc
    assert "OnCalendar=" in timer and "Persistent=true" in timer
    assert "timers.target" in timer


def test_windows_purge_script():
    ps = (ROOT / "deploy/windows/schedule_purge.ps1").read_text(encoding="utf-8")
    assert "purge_visitors.py" in ps and "--yes" in ps
    assert "[int]$Days = 90" in ps
    assert "StartWhenAvailable" in ps and "Register-ScheduledTask" in ps


def test_purge_script_requires_days():
    src = (ROOT / "scripts/purge_visitors.py").read_text(encoding="utf-8")
    assert "required=True" in src  # no silent default retention


def test_dashboard_has_visitor_alert():
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8")
    alert = (ROOT / "frontend/src/VisitorAlert.tsx").read_text(encoding="utf-8")
    assert "<VisitorAlert" in app
    assert 'e.type !== "visitor"' in alert


def test_backup_schedule_files():
    ps = (ROOT / "deploy/windows/schedule_backups.ps1").read_text(encoding="utf-8")
    assert "backup_db.py" in ps and "backup_faces.py" in ps and "StartWhenAvailable" in ps
    svc = (ROOT / "deploy/pi/novadoor-faces-backup.service").read_text(encoding="utf-8")
    timer = (ROOT / "deploy/pi/novadoor-faces-backup.timer").read_text(encoding="utf-8")
    assert "scripts/backup_faces.py" in svc and "__DIR__" in svc and "Persistent=true" in timer
