import { useEffect, useRef } from "react";
import { getStoredToken } from "../api";

// Refresh visible tabs and on returning to a tab, without overlapping requests.
export default function useAutoRefresh(refresh, enabled = true) {
  const latest = useRef(refresh);
  latest.current = refresh;
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let busy = false;
    const token = getStoredToken();
    const isCurrent = () => active && token === getStoredToken();
    const run = async () => {
      if (busy || document.hidden || !isCurrent()) return;
      busy = true;
      try { await latest.current(isCurrent); } catch { /* Retry quietly on the next refresh. */ }
      finally { busy = false; }
    };
    const timer = setInterval(run, 5000);
    window.addEventListener("focus", run);
    document.addEventListener("visibilitychange", run);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", run);
      document.removeEventListener("visibilitychange", run);
    };
  }, [enabled]);
}
