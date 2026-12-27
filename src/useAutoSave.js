import { useCallback, useEffect, useRef, useState } from "react";

const DELAY_MS = 3000;
const RETRY_MS = 15000;

// Open editors with autosave, so that signing out can send their last edits while the session still works.
const openEditors = new Set();
/** Saves everything still waiting. Resolves to true when nothing is left unsaved. */
export const flushAutoSaves = async () => (await Promise.all([...openEditors].map((f) => f()))).every(Boolean);

/**
 * Saves `value` 3 seconds after the last change, and when the component goes away.
 *
 * Saves run one at a time, each with the revision the previous one returned, so the server can tell
 * a stale copy from our own earlier save. `onSave(value, silent)` returns the saved record (with its
 * `revision`) or throws an error with the HTTP `status` (none if the server could not be reached).
 *
 * status: null | "pending" | "saving" | "saved" | "untitled" | "error" | "conflict"
 */
export function useAutoSave({ value, revision, enabled, onSave, onLost }) {
  const [status, setStatusState] = useState(null);
  const statusRef  = useRef(null);
  const latest     = useRef(value);
  const saved      = useRef(value);      // the value the server has, or is being sent
  const rev        = useRef(revision);
  const queue      = useRef(Promise.resolve());
  const timer      = useRef(null);
  const abandoned  = useRef(false);      // the user chose to drop the edits (or deleted the record)
  const mounted    = useRef(true);
  const callbacks  = useRef({});
  latest.current = value;
  callbacks.current = { onSave, onLost };

  const setStatus = useCallback((s) => { statusRef.current = s; if (mounted.current) setStatusState(s); }, []);
  const isDirty = () => latest.current !== saved.current;

  // Resolves to true when everything is saved. Never rejects.
  const save = useCallback((silent = true) => {
    clearTimeout(timer.current);
    const run = async () => {
      if (silent) {
        if (abandoned.current) return true;
        if (!isDirty()) return true;
        if (statusRef.current === "conflict") return false;
        if (!latest.current.title?.trim()) { setStatus("untitled"); return false; }
      }
      const snapshot = latest.current;
      const before = saved.current;
      saved.current = snapshot;
      setStatus("saving");
      try {
        const result = await callbacks.current.onSave({ ...snapshot, revision: rev.current }, silent);
        if (result?.revision) rev.current = result.revision;
        setStatus(isDirty() ? "pending" : "saved");
        return !isDirty();
      } catch (err) {
        saved.current = before;
        const conflict = err?.status === 409;
        if (!conflict && !isDirty()) { setStatus(null); return false; }   // "Save" without edits failed: nothing at risk
        setStatus(conflict ? "conflict" : "error");
        // Try again by itself only when that can help: server unreachable or failing.
        if (mounted.current && (!err?.status || err.status >= 500)) {
          clearTimeout(timer.current);
          timer.current = setTimeout(() => save(), RETRY_MS);
        }
        if (!mounted.current) callbacks.current.onLost?.();
        return false;
      }
    };
    queue.current = queue.current.then(run);
    return queue.current;
  }, [setStatus]);

  useEffect(() => {
    if (!enabled || !isDirty()) return;
    if (statusRef.current === "conflict") return;   // waits for the user's choice
    if (statusRef.current !== "saving") setStatus("pending");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => save(), DELAY_MS);
  }, [value, enabled, save, setStatus]);

  useEffect(() => {
    if (status !== "saved") return;
    const id = setTimeout(() => setStatus(null), 2000);
    return () => clearTimeout(id);
  }, [status, setStatus]);

  // Leaving the page inside the app: send what is still waiting.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimeout(timer.current);
      if (!enabled || abandoned.current || !isDirty()) return;
      if (statusRef.current === "conflict" || !latest.current.title?.trim()) callbacks.current.onLost?.();
      else save();
    };
  }, [enabled, save]);

  useEffect(() => {
    if (!enabled) return undefined;
    const flush = () => (abandoned.current || !isDirty() ? queue.current.then(() => abandoned.current || !isDirty()) : save());
    openEditors.add(flush);
    return () => { openEditors.delete(flush); };
  }, [enabled, save]);

  // Closing or reloading the tab: the browser asks first.
  useEffect(() => {
    const unsaved = enabled && status !== null && status !== "saved";
    if (!unsaved) return;
    const handler = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [enabled, status]);

  // Save over the other person's version.
  const overwrite = useCallback(() => {
    rev.current = undefined;
    saved.current = null;   // counts as unsaved even without edits
    setStatus("pending");
    return save();
  }, [save, setStatus]);
  const setAbandoned = useCallback((v) => { abandoned.current = v; }, []);

  return { status, save, overwrite, setAbandoned, isDirty };
}
