import { useEffect, useState } from "react";
import { ApiError } from "./api";

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[], onAuthFail: () => void) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setError("");
    fn().then((d) => live && setData(d)).catch((e) => {
      if (!live) return;
      if (e instanceof ApiError && e.status === 401) onAuthFail(); else setError(e.message || "Request failed");
    });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, reload: () => setTick((t) => t + 1) };
}
