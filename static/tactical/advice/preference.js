import { accountKey } from '../../platform/academy-progress.js';

// A formal-match preference, independent of first-encounter training hints.
const saved = new Map();
function key() { return "wujiang-hero-advice:" + accountKey(); }

export function advicePreference() {
  const id = key();
  if (!saved.has(id)) {
    let mode;
    try { mode = localStorage.getItem(id); } catch {}
    saved.set(id, mode === "off" || mode === "inspect" ? mode : "auto");
  }
  return saved.get(id);
}

export function saveAdvicePreference(mode) {
  if (!["auto", "inspect", "off"].includes(mode)) return;
  const id = key();
  saved.set(id, mode);
  try { localStorage.setItem(id, mode); } catch {}
}
