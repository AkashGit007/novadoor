import { useState } from "react";
import { AttendanceRow, Employee, Session, addDays, api, attendanceCsv, daysBetween, downloadCsv, fmtHM, todayIST } from "./api";
import { useLoad } from "./hooks";

const MAX_DAYS = 92;

async function inChunks<T, R>(items: T[], size: number, fn: (x: T) => Promise<R>): Promise<R[]> {
  const res: R[] = [];
  for (let i = 0; i < items.length; i += size) res.push(...(await Promise.all(items.slice(i, i + size).map(fn))));
  return res;
}

interface Props { s: Session; out: () => void; open: (code: string, name: string) => void }

/** Everyone's attendance over a date range: one summary line per person, plus CSV exports. */
export default function Report({ s, out, open }: Props) {
  const today = todayIST();
  const [from, setFrom] = useState(today.slice(0, 8) + "01");
  const [to, setTo] = useState(today);
  const [demo, setDemo] = useState(false);
  const span = daysBetween(from, to) + 1;
  const bad = span < 1 ? "“From” must not be after “To”." : span > MAX_DAYS ? `Please choose at most ${MAX_DAYS} days.` : "";

  const rep = useLoad(async () => {
    if (bad) return [];
    const emps = (await api<Employee[]>("/api/employees?active=true", s.token)).filter((e) => demo || !e.employee_code.startsWith("SIM"));
    return inChunks(emps, 6, async (e) => ({
      e, rows: await api<AttendanceRow[]>(`/api/attendance/${encodeURIComponent(e.employee_code)}?from=${from}&to=${to}`, s.token) }));
  }, [from, to, demo], out);

  const data = rep.data ?? [];
  const lines = data.map(({ e, rows }) => {
    const present = rows.filter((r) => r.first_entry !== null);
    const total = present.reduce((a, r) => a + r.total_inside_seconds, 0);
    return { e, days: present.length, total, avg: present.length ? Math.round(total / present.length) : 0,
      review: rows.filter((r) => r.needs_review).length, rows };
  });

  const exportSummary = () => downloadCsv(`attendance_summary_${from}_to_${to}.csv`, [
    ["Code", "Name", "Department", "Days present", "Total inside (hours)", "Average per present day (hours)", "Days needing review"],
    ...lines.map((l) => [l.e.employee_code, l.e.name, l.e.department, l.days, (l.total / 3600).toFixed(2), (l.avg / 3600).toFixed(2), l.review])]);
  const exportDaily = () => downloadCsv(`attendance_daily_${from}_to_${to}.csv`,
    attendanceCsv(lines.flatMap((l) => l.rows).sort((a, b) => a.attendance_date.localeCompare(b.attendance_date) || a.employee_code.localeCompare(b.employee_code))));

  return (<>
    <div className="row">
      <label>From <input type="date" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} /></label>
      <label>To <input type="date" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} /></label>
      <button className="btn ghost" onClick={() => { setFrom(today.slice(0, 8) + "01"); setTo(today); }}>This month</button>
      <button className="btn ghost" onClick={() => { setFrom(addDays(today, -6)); setTo(today); }}>Last 7 days</button>
      <button className="btn ghost" onClick={() => { setFrom(addDays(today, -29)); setTo(today); }}>Last 30 days</button>
    </div>
    <div className="row">
      <label><input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} /> include demo (SIM) people</label>
      <button className="btn ghost" disabled={lines.length === 0} onClick={exportSummary}>Export summary CSV</button>
      <button className="btn ghost" disabled={lines.length === 0} onClick={exportDaily}>Export daily CSV</button>
    </div>
    {(bad || rep.error) && <p className="err">{bad || rep.error}</p>}
    {!bad && !rep.data && !rep.error && <p className="muted">Loading…</p>}
    <div className="panel scroll"><table><thead><tr><th>Code</th><th>Name</th><th>Dept</th><th>Days present</th><th>Total inside</th>
      <th>Average / day</th><th>Needs review</th></tr></thead><tbody>
      {lines.map((l) => (
        <tr key={l.e.employee_code}><td>{l.e.employee_code}</td>
          <td><button className="btn ghost" title="Show history" onClick={() => open(l.e.employee_code, l.e.name)}>{l.e.name}</button></td>
          <td>{l.e.department}</td><td>{l.days}</td><td>{fmtHM(l.total)}</td><td>{l.days ? fmtHM(l.avg) : "–"}</td>
          <td>{l.review > 0 ? <span className="badge warn">{l.review}</span> : 0}</td></tr>))}
      {rep.data && lines.length === 0 && !bad && <tr><td colSpan={7} className="muted">No people to show.</td></tr>}
    </tbody></table></div>
  </>);
}
