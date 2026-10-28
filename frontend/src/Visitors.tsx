import { useEffect, useState } from "react";
import { Session, Visitor, api, fmtDateTime, fmtTime, openLive, todayIST } from "./api";
import { useLoad } from "./hooks";

type Filter = "waiting" | "attended" | "all";
const KIND: Record<string, string> = {
  none: "No reason given", interview: "Interview", delivery: "Delivery", service: "Service / repair", meeting: "Meeting", other: "Other" };

/** People the entrance robot spoke to. Staff mark each one as attended once somebody has dealt with them. */
export default function Visitors({ s, out }: { s: Session; out: () => void }) {
  const [date, setDate] = useState(todayIST());
  const [filter, setFilter] = useState<Filter>("waiting");
  const [msg, setMsg] = useState("");
  const admin = s.role === "ADMIN";
  const query = `date=${date}` + (filter === "waiting" ? "&attended=false" : filter === "attended" ? "&attended=true" : "");
  const vis = useLoad(() => api<Visitor[]>(`/api/visitors?${query}`, s.token), [date, filter], out);

  // A new visitor appears at once (live stream); the timer is the fallback if the stream is down.
  useEffect(() => {
    const t = setInterval(vis.reload, 30000);
    const stop = openLive(s.token, (e) => { if (e.type === "visitor") vis.reload(); }, () => {});
    return () => { clearInterval(t); stop(); };
  }, [s.token]); // eslint-disable-line react-hooks/exhaustive-deps

  const mark = async (v: Visitor, attended: boolean) => {
    setMsg("");
    try { await api(`/api/visitors/${v.id}`, s.token, { method: "PATCH", body: JSON.stringify({ attended }) }); vis.reload(); }
    catch (e) { setMsg((e as Error).message); }
  };

  return (<>
    <div className="row">
      <input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} />
      <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
        <option value="waiting">Waiting</option><option value="attended">Attended</option><option value="all">All</option></select>
      <button className="btn ghost" onClick={vis.reload}>Refresh</button>
      <span className="muted">New visitors appear instantly{admin ? "" : " (an admin marks them attended)"}</span></div>
    {(vis.error || msg) && <p className="err">{vis.error || msg}</p>}
    <div className="panel scroll"><table><thead><tr><th>Time</th><th>Name</th><th>Reason</th><th>Here to meet</th><th>Status</th>{admin && <th></th>}</tr></thead><tbody>
      {vis.data?.map((v) => (<tr key={v.id}>
        <td>{fmtTime(v.occurred_at)}</td>
        <td>{v.name ?? <span className="muted">(gave no name)</span>}</td>
        <td>{v.purpose ?? <span className="muted">–</span>}{v.purpose_kind && v.purpose_kind !== "none" && <span className="muted"> · {KIND[v.purpose_kind] ?? v.purpose_kind}</span>}</td>
        <td>{v.host ?? <span className="muted">–</span>}</td>
        <td>{v.attended
          ? <><span className="badge ok">Attended</span> <span className="muted">{v.attended_at ? fmtDateTime(v.attended_at) : ""}{v.attended_by ? ` · ${v.attended_by}` : ""}</span></>
          : <span className="badge warn">Waiting</span>}</td>
        {admin && <td><button className={v.attended ? "btn ghost" : "btn"} onClick={() => mark(v, !v.attended)}>{v.attended ? "Undo" : "Mark attended"}</button></td>}
      </tr>))}
      {vis.data?.length === 0 && <tr><td colSpan={admin ? 6 : 5} className="muted">{filter === "waiting" ? "Nobody is waiting." : "No visitors for this date."}</td></tr>}
    </tbody></table></div></>);
}
