import { useEffect, useRef, useState } from "react";
import { LiveEvent, Session, openLive } from "./api";

const SOUND_KEY = "novadoor.visitorSound";
const SHOW_MS = 20000;

/** One short, soft two-note chime. Needs a click on the page first (browser rule), which the sound toggle provides. */
function chime(ctx: AudioContext) {
  [660, 880].forEach((f, i) => {
    const o = ctx.createOscillator(); const g = ctx.createGain();
    o.type = "sine"; o.frequency.value = f; o.connect(g); g.connect(ctx.destination);
    const t = ctx.currentTime + i * 0.18;
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.2, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
    o.start(t); o.stop(t + 0.4);
  });
}

interface Alert { key: number; name: string; purpose: string }

/** Banner (and optional chime) whenever the entrance robot logs a new visitor. Shown on every tab. */
export default function VisitorAlert({ s, onNew, goVisitors }: { s: Session; onNew: () => void; goVisitors: () => void }) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [sound, setSound] = useState(() => { try { return localStorage.getItem(SOUND_KEY) === "1"; } catch { return false; } });
  const soundRef = useRef(sound); soundRef.current = sound;
  const ctxRef = useRef<AudioContext | null>(null);
  const onNewRef = useRef(onNew); onNewRef.current = onNew;
  const counter = useRef(0);

  useEffect(() => {
    const stop = openLive(s.token, (e: LiveEvent) => {
      if (e.type !== "visitor") return;
      const key = ++counter.current;
      setAlerts((a) => [...a.slice(-2), { key, name: e.name || "A visitor", purpose: e.purpose || "" }]);
      setTimeout(() => setAlerts((a) => a.filter((x) => x.key !== key)), SHOW_MS);
      onNewRef.current();
      if (soundRef.current && ctxRef.current) { try { chime(ctxRef.current); } catch { /* audio blocked: banner still shows */ } }
    }, () => {});
    return stop;
  }, [s.token]);

  const toggle = () => {
    const next = !sound; setSound(next);
    try { localStorage.setItem(SOUND_KEY, next ? "1" : "0"); } catch { /* private mode */ }
    if (next) { // this click is the user gesture the browser requires
      try { ctxRef.current = ctxRef.current ?? new AudioContext(); void ctxRef.current.resume(); chime(ctxRef.current); } catch { /* no audio support */ }
    }
  };
  // If the page was reloaded with sound already on, the first click anywhere unlocks audio.
  useEffect(() => {
    if (!sound) return;
    const unlock = () => { try { ctxRef.current = ctxRef.current ?? new AudioContext(); void ctxRef.current.resume(); } catch { /* ignore */ } };
    window.addEventListener("click", unlock, { once: true });
    return () => window.removeEventListener("click", unlock);
  }, [sound]);

  return (<>
    <button className="btn ghost soundtoggle" onClick={toggle} title="Play a chime when a visitor arrives">{sound ? "🔔 Sound on" : "🔕 Sound off"}</button>
    {alerts.length > 0 && <div className="alerts" role="alert" aria-live="assertive">
      {alerts.map((a) => (<div className="alert" key={a.key}>
        <div><b>{a.name}</b> is at the entrance{a.purpose ? <> · {a.purpose}</> : null}</div>
        <div className="row">
          <button className="btn" onClick={() => { goVisitors(); setAlerts((x) => x.filter((y) => y.key !== a.key)); }}>Open Visitors</button>
          <button className="btn ghost" onClick={() => setAlerts((x) => x.filter((y) => y.key !== a.key))}>Dismiss</button></div></div>))}
    </div>}</>);
}
