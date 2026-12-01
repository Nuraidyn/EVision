/**
 * Floating AI assistant (bottom right, mounted once in AppLayout).
 *
 * Sends the conversation (bounded) plus the current page context: route, title, language and the
 * small state the page published via useAssistantPageContext. The context sent is shown in the
 * panel ("Context: Inflation research › Methods compared › KZ, h=3") and can be expanded.
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";

import { apiLanguage, askAssistant, boundHistory, compactState, MAX_MESSAGE_CHARS } from "../../api/assistantApi";
import { useAssistant } from "../../context/AssistantContext";
import { useI18n } from "../../context/I18nContext";
import RichText from "./RichText";

const CLOSE_MS = 160;
const FOCUSABLE = 'button:not([disabled]), textarea:not([disabled]), input:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';

let msgSeq = 0;
const msgId = () => {
  msgSeq += 1;
  return `m${Date.now()}-${msgSeq}`;
};

const errorKey = (err) => {
  const code = err?.response?.status;
  if (code === 503) return "assistant.err503";
  if (code === 429) return "assistant.err429";
  return "assistant.errGeneric";
};

function ChatIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
      <path d="M8.5 11h.01M12 11h.01M15.5 11h.01" />
    </svg>
  );
}

function IconButton({ label, onClick, children, testId }) {
  return (
    <button type="button" className="assistant-icon-btn" aria-label={label} title={label} onClick={onClick} data-testid={testId}>
      {children}
    </button>
  );
}

export default function AssistantWidget() {
  const assistant = useAssistant();
  const { t, language } = useI18n();
  const location = useLocation();
  const route = location.pathname;

  const [phase, setPhase] = useState(assistant?.open ? "open" : "closed");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [quota, setQuota] = useState(null);
  const [showData, setShowData] = useState(false);
  const panelRef = useRef(null);
  const inputRef = useRef(null);
  const launcherRef = useRef(null);
  const listRef = useRef(null);
  const abortRef = useRef(null);
  const wasOpenRef = useRef(false);

  const open = Boolean(assistant?.open);
  const minimized = Boolean(assistant?.minimized);
  const messages = assistant?.messages || [];
  const pageContext = assistant?.pageContext;

  /* open/close animation: keep the panel mounted for CLOSE_MS after closing */
  useEffect(() => {
    if (open) {
      setPhase("open");
      return undefined;
    }
    if (phase === "closed") return undefined;
    setPhase("closing");
    const id = setTimeout(() => setPhase("closed"), CLOSE_MS);
    return () => clearTimeout(id);
  }, [open]);

  /* focus the input when opened; return focus to the launcher when closed */
  useEffect(() => {
    if (open && !minimized) {
      inputRef.current?.focus();
    } else if (!open && wasOpenRef.current) {
      launcherRef.current?.focus();
    }
    wasOpenRef.current = open;
  }, [open, minimized]);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy, phase]);

  const routeTitle = t(`assistant.route.${route}`);
  const title = pageContext?.title || (routeTitle !== `assistant.route.${route}` ? routeTitle : route);
  const contextLabel = [title, pageContext?.summary].filter(Boolean).join(" › ");

  const suggestions = (() => {
    if (pageContext?.suggestions?.length) return pageContext.suggestions.slice(0, 3);
    const key = `assistant.suggest.${route}.1`;
    const base = t(key) !== key ? `assistant.suggest.${route}` : "assistant.suggest.default";
    return [1, 2, 3].map((i) => t(`${base}.${i}`));
  })();

  const send = useCallback(
    async (text, base) => {
      const question = String(text || "").trim().slice(0, MAX_MESSAGE_CHARS);
      if (!assistant || !question || busy) return;
      const userMsg = { id: msgId(), role: "user", content: question, context: contextLabel };
      const history = boundHistory([...(base || messages), userMsg]);
      assistant.setMessages(base ? [...base, userMsg] : (prev) => [...prev, userMsg]);
      setInput("");
      setBusy(true);
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      try {
        const data = await askAssistant(
          {
            messages: history,
            page: {
              route,
              title: contextLabel || title,
              language: apiLanguage(language),
              state: compactState(pageContext?.state),
            },
          },
          controller.signal
        );
        if (controller.signal.aborted) return;
        assistant.setMessages((prev) => [...prev, { id: msgId(), role: "assistant", content: data.answer }]);
        setQuota(data.quota || null);
      } catch (err) {
        if (controller.signal.aborted || err?.name === "CanceledError") return;
        assistant.setMessages((prev) => [
          ...prev,
          { id: msgId(), role: "assistant", error: true, content: t(errorKey(err)), retry: question },
        ]);
      } finally {
        if (abortRef.current === controller) setBusy(false);
      }
    },
    [assistant, busy, contextLabel, language, messages, pageContext, route, t, title]
  );

  /* a page asked to open the widget with a question (e.g. "Ask about this chart") */
  useEffect(() => {
    if (open && assistant?.pendingQuestion && !busy) {
      const q = assistant.pendingQuestion;
      assistant.clearPendingQuestion();
      send(q);
    }
  }, [open, assistant?.pendingQuestion, busy]);

  /* drop the failed exchange (the question and the error) and ask again */
  const retry = (msg) => {
    const i = messages.findIndex((m) => m.id === msg.id);
    if (i < 0) return;
    const start = i > 0 && messages[i - 1].role === "user" ? i - 1 : i;
    send(msg.retry, [...messages.slice(0, start), ...messages.slice(i + 1)]);
  };

  const onPanelKeyDown = (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      assistant.closeAssistant();
      return;
    }
    if (e.key !== "Tab" || !panelRef.current) return;
    const items = Array.from(panelRef.current.querySelectorAll(FOCUSABLE));
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const onInputKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(input);
    }
  };

  if (!assistant) return null;

  const shown = open || phase !== "closed";
  const stateJson = pageContext?.state && Object.keys(pageContext.state).length
    ? JSON.stringify(pageContext.state, null, 2)
    : "";

  return (
    <>
      {shown && (
        <div
          ref={panelRef}
          role="dialog"
          aria-modal="false"
          aria-labelledby="assistant-title"
          className={[
            "assistant-panel",
            !open ? "assistant-panel-closing" : "assistant-panel-open",
            minimized ? "assistant-panel-min" : "",
          ].join(" ")}
          data-testid="assistant-panel"
          onKeyDown={onPanelKeyDown}
        >
          <header className="assistant-header">
            <div className="min-w-0">
              <h2 id="assistant-title" className="text-sm font-semibold truncate">{t("assistant.title")}</h2>
              {!minimized && <p className="text-[11px] text-faint truncate">{t("assistant.subtitle")}</p>}
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {!minimized && messages.length > 0 && (
                <IconButton label={t("assistant.newChat")} onClick={assistant.clearConversation} testId="assistant-new">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                    <path d="M12 5v14M5 12h14" />
                  </svg>
                </IconButton>
              )}
              <IconButton
                label={minimized ? t("assistant.restore") : t("assistant.minimize")}
                onClick={() => assistant.setMinimized(!minimized)}
                testId="assistant-minimize"
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                  {minimized ? <path d="M6 15l6-6 6 6" /> : <path d="M5 12h14" />}
                </svg>
              </IconButton>
              <IconButton label={t("assistant.close")} onClick={assistant.closeAssistant} testId="assistant-close">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                  <path d="M6 6l12 12M18 6L6 18" />
                </svg>
              </IconButton>
            </div>
          </header>

          {!minimized && (
            <>
              <div className="assistant-context" data-testid="assistant-context">
                <span className="text-faint">{t("assistant.contextLabel")}:</span>{" "}
                <span className="font-medium">{contextLabel || t("assistant.contextNone")}</span>
                {stateJson && (
                  <button type="button" className="assistant-link ml-2" aria-expanded={showData} onClick={() => setShowData((v) => !v)}>
                    {showData ? t("assistant.hideData") : t("assistant.showData")}
                  </button>
                )}
                {showData && stateJson && (
                  <pre className="assistant-data" data-testid="assistant-data">{stateJson}</pre>
                )}
              </div>

              <div ref={listRef} className="assistant-messages" role="log" aria-live="polite" aria-label={t("assistant.messagesLabel")}>
                {messages.length === 0 && (
                  <div className="space-y-3">
                    <p className="text-sm text-muted">{t("assistant.welcome")}</p>
                    <div className="flex flex-col gap-1.5" role="group" aria-label={t("assistant.suggestionsLabel")}>
                      {suggestions.map((s) => (
                        <button key={s} type="button" className="assistant-chip" onClick={() => send(s)} disabled={busy}>
                          {s}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {messages.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex flex-col items-end gap-0.5">
                      <div className="assistant-bubble assistant-bubble-user">
                        <span className="sr-only">{t("assistant.you")}: </span>
                        {m.content}
                      </div>
                      {m.context && (
                        <p className="text-[10px] text-faint" data-testid="assistant-sent-context">
                          {t("assistant.sentWith", { context: m.context })}
                        </p>
                      )}
                    </div>
                  ) : (
                    <div key={m.id} className="flex flex-col items-start gap-1">
                      <div
                        className={`assistant-bubble assistant-bubble-bot ${m.error ? "assistant-bubble-error" : ""}`}
                        role={m.error ? "alert" : undefined}
                        data-testid={m.error ? "assistant-error" : "assistant-answer"}
                      >
                        <span className="sr-only">{t("assistant.bot")}: </span>
                        {m.error ? m.content : <RichText text={m.content} />}
                      </div>
                      {m.error && m.retry && (
                        <button type="button" className="assistant-link text-xs" onClick={() => retry(m)} disabled={busy}>
                          {t("assistant.retry")}
                        </button>
                      )}
                    </div>
                  )
                )}

                {busy && (
                  <div className="assistant-bubble assistant-bubble-bot" role="status" data-testid="assistant-busy">
                    <span className="assistant-dots" aria-hidden="true"><i /><i /><i /></span>
                    <span className="text-xs text-muted ml-2">{t("assistant.thinking")}</span>
                  </div>
                )}
              </div>

              <form
                className="assistant-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  send(input);
                }}
              >
                <label htmlFor="assistant-input" className="sr-only">{t("assistant.inputLabel")}</label>
                <textarea
                  id="assistant-input"
                  ref={inputRef}
                  rows={2}
                  className="input resize-none text-sm flex-1"
                  placeholder={t("assistant.placeholder")}
                  value={input}
                  maxLength={MAX_MESSAGE_CHARS}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={onInputKeyDown}
                />
                <button type="submit" className="btn-primary px-3 self-end" disabled={busy || !input.trim()}>
                  {t("assistant.send")}
                </button>
              </form>
              <p className="assistant-footnote">
                {t("assistant.disclaimer")}
                {quota && typeof quota.remaining === "number" && (
                  <span data-testid="assistant-quota"> · {t("assistant.quotaLeft", { n: quota.remaining })}</span>
                )}
              </p>
            </>
          )}
        </div>
      )}

      <button
        ref={launcherRef}
        type="button"
        className={`assistant-launcher ${open ? "assistant-launcher-open" : ""}`}
        aria-label={open ? t("assistant.launcherClose") : t("assistant.launcherOpen")}
        aria-expanded={open}
        aria-haspopup="dialog"
        data-testid="assistant-launcher"
        onClick={assistant.toggleAssistant}
      >
        {open ? (
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        ) : (
          <ChatIcon />
        )}
      </button>
    </>
  );
}
