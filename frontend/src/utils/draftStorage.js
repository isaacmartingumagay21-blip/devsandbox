export function userDraftKey(user, name) {
  return `devsandbox.drafts.v1:${user?.role || "unknown"}:${user?.username || user?.id || "anonymous"}:${name}`;
}

export function readDraft(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return fallback;
    const value = JSON.parse(raw);
    if (Array.isArray(fallback)) return Array.isArray(value) ? value : fallback;
    if (fallback !== undefined && (value === null || typeof value !== typeof fallback)) return fallback;
    return value;
  } catch { return fallback; }
}

export function writeDraft(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; }
  catch {
    window.dispatchEvent(new Event("devsandbox-draft-save-failed"));
    return false;
  }
}
