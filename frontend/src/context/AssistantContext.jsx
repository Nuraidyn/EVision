/**
 * Assistant state shared by the floating widget and the pages.
 *
 * - The conversation and the open/minimised state live here, so they survive navigation.
 * - Pages publish what they show with `useAssistantPageContext({ title, summary, state, suggestions, level })`.
 *   Several components on one page may publish (e.g. the research page and its active tab); the
 *   entries are merged by `level` (0 = page, 1 = tab/section): titles are joined with " › ",
 *   summaries with ", ", state objects are shallow-merged, and the deepest suggestions win.
 *   An entry is removed when its component unmounts.
 * - Without an AssistantProvider the hook is a no-op, so pages render unchanged in tests.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

const AssistantContext = createContext(null);

let seq = 0;
const nextId = () => {
  seq += 1;
  return `p${seq}`;
};

export function mergePageContext(entries) {
  const list = Object.values(entries || {}).sort((a, b) => (a.level || 0) - (b.level || 0) || a.seq - b.seq);
  if (!list.length) return null;
  const title = list.map((e) => e.title).filter(Boolean).join(" › ");
  const summary = list.map((e) => e.summary).filter(Boolean).join(", ");
  const state = Object.assign({}, ...list.map((e) => e.state || {}));
  const withSuggestions = [...list].reverse().find((e) => Array.isArray(e.suggestions) && e.suggestions.length);
  return { title, summary, state, suggestions: withSuggestions ? withSuggestions.suggestions : [] };
}

export function AssistantProvider({ children }) {
  const [open, setOpen] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const [messages, setMessages] = useState([]);
  const [entries, setEntries] = useState({});
  const [pendingQuestion, setPendingQuestion] = useState(null);

  const publish = useCallback((id, entry) => {
    setEntries((prev) => ({ ...prev, [id]: { ...entry, seq: prev[id]?.seq ?? Number(id.slice(1)) } }));
  }, []);

  const unpublish = useCallback((id) => {
    setEntries((prev) => {
      if (!(id in prev)) return prev;
      const next = { ...prev };
      delete next[id];
      return next;
    });
  }, []);

  /* Open the widget; with a question, the widget sends it once it is open. */
  const openAssistant = useCallback((question) => {
    setOpen(true);
    setMinimized(false);
    if (typeof question === "string" && question.trim()) setPendingQuestion(question.trim());
  }, []);
  const closeAssistant = useCallback(() => setOpen(false), []);
  const toggleAssistant = useCallback(() => {
    setOpen((o) => !o);
    setMinimized(false);
  }, []);
  const clearConversation = useCallback(() => setMessages([]), []);
  const clearPendingQuestion = useCallback(() => setPendingQuestion(null), []);

  const pageContext = useMemo(() => mergePageContext(entries), [entries]);

  const value = useMemo(
    () => ({
      open,
      minimized,
      setMinimized,
      messages,
      setMessages,
      pageContext,
      pendingQuestion,
      publish,
      unpublish,
      openAssistant,
      closeAssistant,
      toggleAssistant,
      clearConversation,
      clearPendingQuestion,
    }),
    [open, minimized, messages, pageContext, pendingQuestion, publish, unpublish, openAssistant,
      closeAssistant, toggleAssistant, clearConversation, clearPendingQuestion]
  );

  return <AssistantContext.Provider value={value}>{children}</AssistantContext.Provider>;
}

/** Full assistant API; null outside an AssistantProvider. */
export function useAssistant() {
  return useContext(AssistantContext);
}

/**
 * Publish what this page/section shows to the assistant. Pass null to publish nothing.
 * entry: { title?, summary?, state?: object (small, non-sensitive), suggestions?: string[], level?: number }
 */
export function useAssistantPageContext(entry) {
  const ctx = useContext(AssistantContext);
  const publish = ctx?.publish;
  const unpublish = ctx?.unpublish;
  const idRef = useRef(null);
  if (idRef.current === null) idRef.current = nextId();
  const key = entry ? JSON.stringify(entry) : "";

  useEffect(() => {
    if (!publish) return;
    if (key) publish(idRef.current, JSON.parse(key));
    else unpublish(idRef.current);
  }, [key, publish, unpublish]);

  useEffect(() => () => unpublish?.(idRef.current), [unpublish]);
}

export default AssistantContext;
