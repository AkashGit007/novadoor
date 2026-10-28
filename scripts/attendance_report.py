"""Print one day's attendance. Optionally rebuild all derived data from the raw events first.

    python scripts/attendance_report.py                    # today (office timezone)
    python scripts/attendance_report.py --date 2026-10-15
    python scripts/attendance_report.py --rebuild          # recompute attendance + presence from movement_events
    python scripts/attendance_report.py --events           # also list each raw event (anomalies marked)
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.models import Attendance, Employee, EmployeePresence, MovementEvent, UnknownEvent  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.services.attendance_rules import format_hms  # noqa: E402
from backend.app.services.event_service import _utc, rebuild_all  # noqa: E402


def _hm(dt, tz) -> str:
    return _utc(dt).astimezone(tz).strftime("%H:%M:%S") if dt else "-"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", type=date.fromisoformat, default=None)
    ap.add_argument("--db-url", default=None)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--events", action="store_true")
    args = ap.parse_args()

    st = Settings.from_env()
    factory = make_session_factory(make_engine(args.db_url or st.database_url))
    day = args.date or datetime.now(timezone.utc).astimezone(st.tz).date()

    with factory() as s:
        if args.rebuild:
            print(f"Rebuilt {rebuild_all(s, tz=st.tz, overnight=st.allow_overnight)} employee-day(s).")
        rows = s.execute(select(Attendance, Employee).join(Employee, Employee.id == Attendance.employee_id)
                         .where(Attendance.attendance_date == day).order_by(Employee.employee_code)).all()
        print(f"\nAttendance for {day} ({st.office_timezone})")
        print(f"{'CODE':<12}{'NAME':<22}{'FIRST IN':<10}{'LAST OUT':<10}{'INSIDE':<9}{'BREAK':<8}{'STATUS':<13}NOTES")
        for a, e in rows:
            print(f"{e.employee_code:<12}{e.name[:20]:<22}{_hm(a.first_entry, st.tz):<10}{_hm(a.last_exit, st.tz):<10}"
                  f"{format_hms(a.total_time_inside_seconds):<9}{format_hms(a.break_seconds):<8}"
                  f"{a.attendance_status:<13}{','.join(a.review_reasons or [])}")
        if not rows:
            print("(no attendance rows for this date)")

        inside = s.scalars(select(Employee.name).join(EmployeePresence, EmployeePresence.employee_id == Employee.id)
                           .where(EmployeePresence.state == "INSIDE").order_by(Employee.name)).all()
        print(f"\nInside right now: {', '.join(inside) if inside else 'nobody'}")
        n_unknown = len(s.scalars(select(UnknownEvent.id)).all())
        print(f"Unknown-person / unregistered events stored (all time): {n_unknown}")

        if args.events:
            print("\nRaw events:")
            for ev, e in s.execute(select(MovementEvent, Employee).join(Employee, Employee.id == MovementEvent.employee_id)
                                   .where(MovementEvent.attendance_date == day)
                                   .order_by(MovementEvent.occurred_at, MovementEvent.id)).all():
                flag = f"   <-- {ev.anomaly_reason}" if ev.is_anomalous else ""
                print(f"  {_hm(ev.occurred_at, st.tz)}  {ev.event_type:<3} {e.employee_code:<10} track={ev.track_id} conf={ev.confidence:.2f}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
