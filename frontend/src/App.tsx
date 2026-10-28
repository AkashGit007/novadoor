import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import Detail from "./Detail";
import Report from "./Report";
import VisitorAlert from "./VisitorAlert";
import Visitors from "./Visitors";
import { useLoad } from "./hooks";
import {
  AttendanceRow, Employee, LiveEvent, Session, Summary, UnknownEvent, api, fmtDateTime, fmtHM, fmtTime,
  attendanceCsv, downloadCsv, loadSession, login, openLive, saveSession, todayIST,
} from "./api";

type Tab = "today" | "people" | "report" | "visitors" | "live" | "review";
const STATUS: Record<string, [string, string]> = {
  IN_PROGRESS: ["In office", "ok"], COMPLETE: ["Complete", "muted"], NEEDS_REVIEW: ["Needs review", "warn"] };

function Login({ onDone }: { onDone: (s: Session) => void }) {
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { onDone(await login(u, p)); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="login" onSubmit={submit}>
      <div className="brand"><span className="mark" aria-hidden="true" /><span className="t">NovaDoor<small>Attendance</small></span></div>
      <p className="lead">Sign in to see who is in the office today.</p>
      <div className="panel">
        <input placeholder="Username" value={u} onChange={(e) => setU(e.target.value)} autoFocus autoComplete="username" />
        <input placeholder="Password" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" />
        {err && <div className="err">{err}</div>}
        <button className="btn" disabled={busy || !u || !p}>{busy ? "Signing in…" : "Sign in"}</button>
      </div>
    </form>
  );
}

const Card = ({ n, l, tone = "" }: { n: ReactNode; l: string; tone?: string }) => <div className={`card ${tone}`}><div className="n">{n}</div><div className="l">{l}</div></div>;

type Open = (code: string, name: string) => void;

function Today({ s, out, open }: { s: Session; out: () => void; open: Open }) {
  const [date, setDate] = useState(todayIST());
  const sum = useLoad(() => api<Summary>(`/api/dashboard/summary?date=${date}`, s.token), [date], out);
  const att = useLoad(() => api<{ rows: AttendanceRow[] }>(`/api/attendance?date=${date}`, s.token), [date], out);
  useEffect(() => { const t = setInterval(() => { sum.reload(); att.reload(); }, 30000); return () => clearInterval(t); }, [date]); // eslint-disable-line
  const d = sum.data;
  return (<>
    <div className="row"><input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} />
      <button className="btn ghost" onClick={() => { sum.reload(); att.reload(); }}>Refresh</button>
      <button className="btn ghost" disabled={!att.data?.rows.length} onClick={() => att.data && downloadCsv(`attendance_${date}.csv`, attendanceCsv(att.data.rows))}>Export CSV</button>
      <span className="muted">Auto-refreshes every 30 s</span></div>
    {(sum.error || att.error) && <p className="err">{sum.error || att.error}</p>}
    {d && <div className="summary">
      <div className="hero"><div className="n">{d.inside_now}</div><div className="l">in the office now</div>
        <div className="meter" role="img" aria-label={`${d.present} of ${d.active_employees} present`}>
          <i style={{ width: `${d.active_employees > 0 ? Math.min(100, Math.round((d.present * 100) / d.active_employees)) : 0}%` }} /></div>
        <div className="sub">{d.present} of {d.active_employees} present today</div></div>
      <div className="cards">
        <Card n={d.absent} l="Absent" tone={d.absent > 0 ? "bad" : ""} /><Card n={d.needs_review} l="Need review" tone={d.needs_review > 0 ? "warn" : ""} />
        <Card n={d.unknown_events} l="Unknown people" tone={d.unknown_events > 0 ? "warn" : ""} /><Card n={fmtHM(d.average_inside_seconds)} l="Average time inside" /></div></div>}
    <div className="panel scroll"><table><thead><tr><th>Code</th><th>Name</th><th>Dept</th><th>First in</th><th>Last out</th>
      <th>Inside</th><th>Break</th><th>Status</th><th>Notes</th></tr></thead><tbody>
      {att.data?.rows.map((r) => { const [label, cls] = STATUS[r.status] ?? [r.status, "muted"]; return (
        <tr key={r.employee_code}><td>{r.employee_code}</td><td><button className="btn ghost" title="Show history" onClick={() => open(r.employee_code, r.name)}>{r.name}</button></td><td>{r.department}</td><td>{fmtTime(r.first_entry)}</td>
          <td>{fmtTime(r.last_exit)}</td><td>{fmtHM(r.total_inside_seconds)}</td><td>{fmtHM(r.break_seconds)}</td>
          <td><span className={`badge ${cls}`}>{label}</span></td><td className="muted">{r.review_reasons.join(", ")}</td></tr>); })}
      {att.data && att.data.rows.length === 0 && <tr><td colSpan={9} className="muted">No attendance for this date.</td></tr>}
    </tbody></table></div></>);
}

function People({ s, out, open }: { s: Session; out: () => void; open: Open }) {
  const [q, setQ] = useState(""); const [all, setAll] = useState(false); const [msg, setMsg] = useState("");
  const [f, setF] = useState({ employee_code: "", name: "", department: "" });
  const emp = useLoad(() => api<Employee[]>(`/api/employees?${all ? "" : "active=true&"}q=${encodeURIComponent(q)}`, s.token), [q, all], out);
  const admin = s.role === "ADMIN";
  const act = async (fn: () => Promise<unknown>) => { setMsg(""); try { await fn(); emp.reload(); } catch (e) { setMsg((e as Error).message); } };
  const presence = (e: Employee) => e.presence_state === "INSIDE" ? <span className="badge ok">Inside</span>
    : e.presence_state === "OUTSIDE" ? <span className="badge muted">Outside</span> : <span className="muted">–</span>;
  return (<>
    <div className="row"><input placeholder="Search name or code" value={q} onChange={(e) => setQ(e.target.value)} />
      <label><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> include inactive</label></div>
    {(emp.error || msg) && <p className="err">{emp.error || msg}</p>}
    <div className="panel scroll"><table><thead><tr><th>Code</th><th>Name</th><th>Dept</th><th>Presence</th><th>Since</th><th></th>{admin && <th></th>}</tr></thead><tbody>
      {emp.data?.map((e) => (<tr key={e.employee_code}><td>{e.employee_code}</td>
        <td>{admin ? <button className="btn ghost" title="Rename" onClick={() => { const n = prompt("New name", e.name); if (n && n.trim() && n !== e.name)
          act(() => api(`/api/employees/${e.employee_code}`, s.token, { method: "PATCH", body: JSON.stringify({ name: n.trim() }) })); }}>{e.name} ✎</button> : e.name}
          {!e.active && <span className="badge warn"> inactive</span>}</td>
        <td>{e.department}</td><td>{presence(e)}</td><td className="muted">{e.presence_since ? fmtDateTime(e.presence_since) : ""}</td>
        <td><button className="btn ghost" onClick={() => open(e.employee_code, e.name)}>History</button></td>
        {admin && <td><button className="btn ghost" onClick={() => act(() => api(`/api/employees/${e.employee_code}`, s.token,
          { method: "PATCH", body: JSON.stringify({ active: !e.active }) }))}>{e.active ? "Deactivate" : "Reactivate"}</button></td>}</tr>))}
    </tbody></table></div>
    {admin && <form className="panel row" onSubmit={(ev) => { ev.preventDefault(); act(async () => {
        await api("/api/employees", s.token, { method: "POST", body: JSON.stringify(f) }); setF({ employee_code: "", name: "", department: "" }); }); }}>
      <b>Add employee record</b>
      <input placeholder="Code (same as enrollment, e.g. E002)" value={f.employee_code} onChange={(e) => setF({ ...f, employee_code: e.target.value })} />
      <input placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <input placeholder="Department" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })} />
      <button className="btn" disabled={!f.employee_code || !f.name}>Add</button>
      <span className="muted">Face enrollment is still done with enroll_cli.py.</span></form>}
  </>);
}

function Live({ s }: { s: Session }) {
  const [events, setEvents] = useState<LiveEvent[]>([]); const [ok, setOk] = useState(false);
  useEffect(() => openLive(s.token, (e) => setEvents((p) => [e, ...p].slice(0, 100)), setOk), [s.token]);
  return (<>
    <p><span className={`dot ${ok ? "on" : ""}`} />{ok ? "Connected: new IN/OUT events appear instantly" : "Reconnecting…"}</p>
    <div className="panel scroll"><table><thead><tr><th>Time</th><th>Who</th><th>Direction</th><th>Note</th></tr></thead><tbody>
      {events.map((e, i) => (<tr key={i}><td>{fmtDateTime(e.occurred_at)}</td>
        <td>{e.type === "unknown" ? <span className="warn">Unknown person</span>
          : e.type === "visitor" ? <span className="warn">Visitor: {e.name || "gave no name"}</span> : `${e.name} (${e.employee_code})`}</td>
        <td>{e.type === "visitor" ? <span className="badge warn">VISITOR</span>
          : <span className={`badge ${(e.event_type ?? e.direction) === "IN" ? "ok" : "muted"}`}>{e.event_type ?? e.direction ?? "?"}</span>}</td>
        <td className="warn">{e.type === "visitor" ? (e.purpose ?? "") : e.anomalous ? e.anomaly_reason : ""}</td></tr>))}
      {events.length === 0 && <tr><td colSpan={4} className="muted">Waiting for events (shows only events that arrive while this page is open).</td></tr>}
    </tbody></table></div></>);
}

function Review({ s, out }: { s: Session; out: () => void }) {
  const admin = s.role === "ADMIN";
  const unk = useLoad(() => api<UnknownEvent[]>("/api/unknown-events?reviewed=false&limit=100", s.token), [], out);
  const [f, setF] = useState({ employee_code: "", event_type: "OUT", when: "", note: "" }); const [msg, setMsg] = useState("");
  const mark = async (id: number) => { try { await api(`/api/unknown-events/${id}`, s.token, { method: "PATCH", body: JSON.stringify({ reviewed: true }) }); unk.reload(); } catch (e) { setMsg((e as Error).message); } };
  const add = async (ev: FormEvent) => { ev.preventDefault(); setMsg("");
    try { await api("/api/events/manual", s.token, { method: "POST", body: JSON.stringify({ employee_code: f.employee_code.trim(),
      event_type: f.event_type, occurred_at: new Date(f.when).toISOString(), note: f.note }) });
      setMsg("Correction saved and audited."); setF({ ...f, note: "" }); } catch (e) { setMsg((e as Error).message); } };
  return (<>
    {admin && <form className="panel row" onSubmit={add}><b>Add a missed IN/OUT</b>
      <input placeholder="Code (E001)" value={f.employee_code} onChange={(e) => setF({ ...f, employee_code: e.target.value })} />
      <select value={f.event_type} onChange={(e) => setF({ ...f, event_type: e.target.value })}><option>IN</option><option>OUT</option></select>
      <input type="datetime-local" value={f.when} onChange={(e) => setF({ ...f, when: e.target.value })} />
      <input placeholder="Reason (required, min 3 characters)" style={{ minWidth: 260 }} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      <button className="btn" disabled={!f.employee_code || !f.when || f.note.trim().length < 3}>Save correction</button></form>}
    {(msg || unk.error) && <p className={msg.includes("saved") ? "ok" : "err"}>{msg || unk.error}</p>}
    <div className="panel scroll"><b>Unreviewed unknown-person events</b><table><thead><tr><th>Time</th><th>Camera</th><th>Direction</th><th>Confidence</th><th>Reason</th>{admin && <th></th>}</tr></thead><tbody>
      {unk.data?.map((u) => (<tr key={u.id}><td>{fmtDateTime(u.occurred_at)}</td><td>{u.camera_id}</td><td>{u.direction ?? "?"}</td>
        <td>{u.confidence.toFixed(2)}</td><td className="muted">{u.reason}</td>{admin && <td><button className="btn ghost" onClick={() => mark(u.id)}>Mark reviewed</button></td>}</tr>))}
      {unk.data?.length === 0 && <tr><td colSpan={6} className="muted">Nothing to review.</td></tr>}
    </tbody></table></div></>);
}

/** Number of today's visitors nobody has attended yet, shown on the Visitors tab. */
function WaitingBadge({ s, out, bump }: { s: Session; out: () => void; bump: number }) {
  const w = useLoad(() => api<{ waiting: number }>("/api/visitors/waiting", s.token), [s.token], out);
  useEffect(() => { if (bump > 0) w.reload(); }, [bump]); // eslint-disable-line
  useEffect(() => { const t = setInterval(w.reload, 20000); return () => clearInterval(t); }, [s.token]); // eslint-disable-line
  return w.data && w.data.waiting > 0 ? <span className="pill" title="Visitors waiting today">{w.data.waiting}</span> : null;
}

export default function App() {
  const [s, setS] = useState<Session | null>(loadSession()); const [tab, setTab] = useState<Tab>("today");
  const [detail, setDetail] = useState<{ code: string; name: string } | null>(null);
  const [bump, setBump] = useState(0);
  const set = (x: Session | null) => { saveSession(x); setS(x); };
  const out = useCallback(() => set(null), []);
  if (!s) return <Login onDone={set} />;
  const allTabs: [Tab, string][] = [["today", "Today"], ["people", "People"], ["report", "Report"], ["visitors", "Visitors"], ["live", "Live"], ["review", "Review"]];
  const tabs = allTabs.filter(([k]) => k !== "review" || s.role === "ADMIN"); // Review needs admin-only endpoints
  const sub: Record<Tab, string> = {
    today: "Who is in the office, and for how long", people: "Employee records and who is inside now", report: "Attendance over a date range",
    visitors: "People the entrance robot has met", live: "Door activity as it happens", review: "Corrections and unknown people" };
  const title = allTabs.find(([k]) => k === tab)?.[1] ?? "";
  return (<div className="shell">
    <aside className="side"><div className="brand"><span className="mark" aria-hidden="true" /><span className="t">NovaDoor<small>Attendance</small></span></div>
      <nav>{tabs.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setDetail(null); setTab(k); }}>{l}{k === "visitors" && <WaitingBadge s={s} out={out} bump={bump} />}</button>)}</nav>
      <div className="who">
        <VisitorAlert s={s} onNew={() => setBump((b) => b + 1)} goVisitors={() => { setDetail(null); setTab("visitors"); }} />
        <div className="me">{s.username}<span>{s.role === "ADMIN" ? "Administrator" : "Viewer"}</span></div>
        <button className="btn ghost" onClick={out}>Sign out</button></div></aside>
    <main>{!detail && <div className="pagehead"><h2>{title}</h2><p>{sub[tab]}</p></div>}
      {detail && <Detail s={s} out={out} code={detail.code} name={detail.name} back={() => setDetail(null)} />}
      {!detail && tab === "today" && <Today s={s} out={out} open={(code, name) => setDetail({ code, name })} />}
      {!detail && tab === "people" && <People s={s} out={out} open={(code, name) => setDetail({ code, name })} />}
      {!detail && tab === "report" && <Report s={s} out={out} open={(code, name) => setDetail({ code, name })} />}
      {!detail && tab === "visitors" && <Visitors s={s} out={out} />}
      {!detail && tab === "live" && <Live s={s} />}{!detail && tab === "review" && s.role === "ADMIN" && <Review s={s} out={out} />}</main></div>);
}
