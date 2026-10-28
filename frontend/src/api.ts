export type Role = "ADMIN" | "VIEWER";
export interface Session { token: string; username: string; role: Role }
export interface Summary { date: string; timezone: string; active_employees: number; present: number; absent: number;
  inside_now: number; needs_review: number; unknown_events: number; average_inside_seconds: number }
export interface AttendanceRow { attendance_date: string; employee_code: string; name: string; department: string;
  first_entry: string | null; last_exit: string | null; status: "IN_PROGRESS" | "COMPLETE" | "NEEDS_REVIEW";
  entries_count: number; exits_count: number; total_inside_seconds: number; break_seconds: number;
  needs_review: boolean; review_reasons: string[] }
export interface Employee { employee_code: string; name: string; department: string; email: string | null;
  active: boolean; presence_state: "INSIDE" | "OUTSIDE" | "UNKNOWN"; presence_since: string | null }
export interface UnknownEvent { id: number; occurred_at: string; camera_id: string; direction: string | null;
  confidence: number; reason: string; reviewed: boolean }
export interface MovementEvent { id: number; employee_code: string; name: string; event_type: "IN" | "OUT"; occurred_at: string;
  camera_id: string; track_id: number; confidence: number; is_anomalous: boolean; anomaly_reason: string | null }
export interface LiveEvent { type: "movement" | "unknown" | "visitor"; occurred_at: string; name?: string | null; employee_code?: string;
  event_type?: string; direction?: string | null; camera_id?: string; anomalous?: boolean; anomaly_reason?: string | null;
  purpose?: string | null; visitor_id?: number }
export interface Visitor { id: number; occurred_at: string; name: string | null; purpose: string | null; purpose_kind: string | null;
  host: string | null; status: "complete" | "name_only" | "no_purpose" | "no_answer" | string; camera_id: string; attended: boolean;
  attended_at: string | null; attended_by: string | null }

const KEY = "novadoor.session";
export const loadSession = (): Session | null => {
  try { return JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch { return null; }
};
export const saveSession = (s: Session | null) => {
  try { s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY); } catch { /* private mode */ }
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function detail(r: Response): Promise<string> {
  try {
    const j = await r.json();
    if (typeof j.detail === "string") return j.detail;
    if (Array.isArray(j.detail)) return j.detail.map((d: { msg?: string }) => d.msg).join("; ");
  } catch { /* not JSON */ }
  return `HTTP ${r.status}`;
}

export async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(init.headers || {}) } });
  if (!r.ok) throw new ApiError(r.status, await detail(r));
  return r.json() as Promise<T>;
}

export async function login(username: string, password: string): Promise<Session> {
  const t = await api<{ access_token: string; username: string; role: Role }>("/api/auth/login", null,
    { method: "POST", body: JSON.stringify({ username, password }) });
  return { token: t.access_token, username: t.username, role: t.role };
}

/** Server-Sent Events over fetch(), because the browser's EventSource cannot send the Authorization header. */
export function openLive(token: string, onEvent: (e: LiveEvent) => void, onStatus: (ok: boolean) => void): () => void {
  const ctrl = new AbortController();
  let stopped = false;
  (async () => {
    while (!stopped) {
      try {
        const r = await fetch("/api/live", { headers: { Authorization: `Bearer ${token}` }, signal: ctrl.signal });
        if (!r.ok || !r.body) throw new Error(`HTTP ${r.status}`);
        onStatus(true);
        const reader = r.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i: number;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const block = buf.slice(0, i);
            buf = buf.slice(i + 2);
            const data = block.split("\n").find((l) => l.startsWith("data: "));
            if (data) { try { onEvent(JSON.parse(data.slice(6))); } catch { /* ignore a bad frame */ } }
          }
        }
      } catch { /* network drop or abort: fall through to retry */ }
      onStatus(false);
      if (!stopped) await new Promise((res) => setTimeout(res, 3000));
    }
  })();
  return () => { stopped = true; ctrl.abort(); };
}

export const TZ = "Asia/Kolkata";
export const fmtTime = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }) : "–";
export const fmtDateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: TZ, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const fmtHM = (s: number) => `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
export const todayIST = () => new Date().toLocaleDateString("en-CA", { timeZone: TZ });

export const addDays = (d: string, n: number) => {
  const t = new Date(`${d}T00:00:00Z`); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10);
};
export const daysBetween = (a: string, b: string) => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);

/** One CSV cell. Text starting with = + - @ is prefixed with ' so Excel never runs it as a formula. */
const cell = (v: string | number | null | undefined) => {
  let t = String(v ?? "");
  if (typeof v === "string" && /^[=+\-@\t\r]/.test(t)) t = "'" + t;
  return /[",\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
};
/** Downloads rows as a CSV file (UTF-8 with BOM so Excel shows names correctly). Done in the browser, nothing is uploaded. */
export function downloadCsv(filename: string, rows: (string | number | null)[][]) {
  const text = "\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a"); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const hhmm = (iso: string | null) => (iso ? fmtTime(iso) : "");
export const attendanceCsv = (rows: AttendanceRow[]): (string | number | null)[][] => [
  ["Date", "Code", "Name", "Department", "First in", "Last out", "Inside (hours)", "Break (hours)", "Entries", "Exits", "Status", "Notes"],
  ...rows.map((r) => [r.attendance_date, r.employee_code, r.name, r.department, hhmm(r.first_entry), hhmm(r.last_exit),
    (r.total_inside_seconds / 3600).toFixed(2), (r.break_seconds / 3600).toFixed(2), r.entries_count, r.exits_count, r.status,
    r.review_reasons.join("; ")]),
];
