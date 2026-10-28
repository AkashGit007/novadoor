import { useState } from "react";
import {
  AttendanceRow, MovementEvent, Session, addDays, api, attendanceCsv, daysBetween, downloadCsv, fmtHM, fmtTime, todayIST,
} from "./api";
import { useLoad } from "./hooks";

const MAX_DAYS = 92; // same limit as the backend (GET /api/attendance/{code})
const STATUS: Record<string, [string, string]> = {
  IN_PROGRESS: ["In office", "ok"], COMPLETE: ["Complete", "muted"], NEEDS_REVIEW: ["Needs review", "warn"] };

interface Props { s: Session; out: () => void; code: string; name: string; back: () => void }

/** Bars = hours inside per day (oldest on the left), labelled with the date and the hours. Orange bar = day needs review. */
function Bars({ rows }: { rows: AttendanceRow[] }) {
  const days = [...rows].reverse();
  if (days.length === 0) return null;
  const W = 600, H = 100, TOP = 14, BOTTOM = 18, gap = 2;
  const max = Math.max(3600, ...days.map((d) => d.total_inside_seconds));
  const bw = W / days.length;
  const everyLabel = Math.max(1, Math.ceil(days.length / 12));   // thin out labels on long ranges
  const showValues = days.length <= 16;
  return (
    <svg className="bars" viewBox={`0 0 ${W} ${TOP + H + BOTTOM}`} width="100%" role="img" aria-label="Hours inside per day">
      {days.map((d, i) => {
        const h = (d.total_inside_seconds / max) * H;
        const cx = i * bw + bw / 2;
        return (
          <g key={d.attendance_date}>
            <rect className={d.needs_review ? "rev" : ""} x={i * bw + gap / 2} y={TOP + H - h}
              width={Math.max(1, bw - gap)} height={h}>
              <title>{`${d.attendance_date}: ${fmtHM(d.total_inside_seconds)}`}</title>
            </rect>
            {showValues && d.total_inside_seconds > 0 && <text x={cx} y={TOP + H - h - 3} textAnchor="middle">{fmtHM(d.total_inside_seconds)}</text>}
            {i % everyLabel === 0 && <text x={cx} y={TOP + H + 12} textAnchor="middle">{d.attendance_date.slice(5)}</text>}
          </g>
        );
      })}
    </svg>
  );
}

export default function Detail({ s, out, code, name, back }: Props) {
  const today = todayIST();
  const [from, setFrom] = useState(addDays(today, -29));
  const [to, setTo] = useState(today);
  const [day, setDay] = useState<string | null>(null);
  const span = daysBetween(from, to) + 1;
  const bad = span < 1 ? "“From” must not be after “To”." : span > MAX_DAYS ? `Please choose at most ${MAX_DAYS} days.` : "";

  const hist = useLoad(() => bad ? Promise.resolve([] as AttendanceRow[])
    : api<AttendanceRow[]>(`/api/attendance/${encodeURIComponent(code)}?from=${from}&to=${to}`, s.token), [code, from, to], out);
  const evs = useLoad(() => day
    ? api<MovementEvent[]>(`/api/events?date=${day}&code=${encodeURIComponent(code)}&limit=500`, s.token)
    : Promise.resolve([] as MovementEvent[]), [code, day], out);

  const rows = hist.data ?? [];
  const present = rows.filter((r) => r.first_entry !== null);
  const total = present.reduce((a, r) => a + r.total_inside_seconds, 0);
  const review = rows.filter((r) => r.needs_review).length;
  const shown = rows[0]?.name ?? name;

  return (<>
    <div className="row"><button className="btn ghost" onClick={back}>← Back</button>
      <h2 style={{ margin: 0 }}>{shown} <span className="muted">({code})</span></h2></div>
    <div className="row">
      <label>From <input type="date" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} /></label>
      <label>To <input type="date" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} /></label>
      <button className="btn ghost" onClick={() => { setFrom(addDays(today, -6)); setTo(today); }}>Last 7 days</button>
      <button className="btn ghost" onClick={() => { setFrom(addDays(today, -29)); setTo(today); }}>Last 30 days</button>
      <button className="btn ghost" disabled={rows.length === 0}
        onClick={() => downloadCsv(`attendance_${code}_${from}_to_${to}.csv`, attendanceCsv([...rows].reverse()))}>Export CSV</button>
    </div>
    {(bad || hist.error) && <p className="err">{bad || hist.error}</p>}
    {!bad && hist.data && (<>
      <div className="cards">
        <div className="card"><div className="n">{present.length}</div><div className="l">Days present</div></div>
        <div className="card"><div className="n">{fmtHM(total)}</div><div className="l">Total time inside</div></div>
        <div className="card"><div className="n">{present.length ? fmtHM(Math.round(total / present.length)) : "–"}</div><div className="l">Average per present day</div></div>
        <div className="card"><div className="n">{review}</div><div className="l">Days needing review</div></div>
      </div>
      {rows.length > 0 && <div className="panel"><Bars rows={rows} /></div>}
    </>)}
    <div className="panel scroll"><table><thead><tr><th>Date</th><th>First in</th><th>Last out</th><th>Inside</th><th>Break</th>
      <th>Status</th><th>Notes</th><th></th></tr></thead><tbody>
      {rows.map((r) => { const [label, cls] = STATUS[r.status] ?? [r.status, "muted"]; return (
        <tr key={r.attendance_date}><td>{r.attendance_date}</td><td>{fmtTime(r.first_entry)}</td><td>{fmtTime(r.last_exit)}</td>
          <td>{fmtHM(r.total_inside_seconds)}</td><td>{fmtHM(r.break_seconds)}</td>
          <td><span className={`badge ${cls}`}>{label}</span></td><td className="muted">{r.review_reasons.join(", ")}</td>
          <td><button className="btn ghost" onClick={() => setDay(day === r.attendance_date ? null : r.attendance_date)}>
            {day === r.attendance_date ? "Hide events" : "Events"}</button></td></tr>); })}
      {hist.data && rows.length === 0 && !bad && <tr><td colSpan={8} className="muted">No attendance records in this period.</td></tr>}
    </tbody></table></div>
    {day && <div className="panel scroll"><b>Door events on {day}</b>
      {evs.error && <p className="err">{evs.error}</p>}
      <table><thead><tr><th>Time</th><th>Direction</th><th>Camera</th><th>Confidence</th><th>Note</th></tr></thead><tbody>
        {[...(evs.data ?? [])].reverse().map((e) => (
          <tr key={e.id}><td>{fmtTime(e.occurred_at)}</td>
            <td><span className={`badge ${e.event_type === "IN" ? "ok" : "muted"}`}>{e.event_type}</span></td>
            <td>{e.camera_id === "manual" ? "manual correction" : e.camera_id}</td><td>{e.confidence.toFixed(2)}</td>
            <td className="warn">{e.is_anomalous ? e.anomaly_reason : ""}</td></tr>))}
        {evs.data && evs.data.length === 0 && <tr><td colSpan={5} className="muted">No events on this day.</td></tr>}
      </tbody></table></div>}
  </>);
}
