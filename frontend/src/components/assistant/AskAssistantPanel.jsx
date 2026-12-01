/**
 * Inline entry point to the assistant (used on the Compare page where the AI chart agent was):
 * a short explanation and question buttons that open the floating widget and ask right away.
 */
import React from "react";

import { useAssistant } from "../../context/AssistantContext";
import { useI18n } from "../../context/I18nContext";

export default function AskAssistantPanel({ hasData, questions = [] }) {
  const { t } = useI18n();
  const assistant = useAssistant();
  if (!assistant) return null;

  return (
    <section className="panel-wide space-y-3" data-testid="ask-assistant-panel">
      <div>
        <h3 className="panel-title">{t("assistant.askPanel.title")}</h3>
        <p className="text-xs text-muted mt-2">{t("assistant.askPanel.subtitle")}</p>
      </div>
      {!hasData && <p className="text-xs text-faint">{t("assistant.askPanel.noData")}</p>}
      <div className="flex flex-wrap gap-2">
        {hasData &&
          questions.map((q) => (
            <button key={q} type="button" className="tab text-left" onClick={() => assistant.openAssistant(q)}>
              {q}
            </button>
          ))}
        <button type="button" className="btn-primary" onClick={() => assistant.openAssistant()}>
          {t("assistant.askPanel.open")}
        </button>
      </div>
    </section>
  );
}
