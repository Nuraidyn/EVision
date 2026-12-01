/**
 * Minimal, safe rendering of the assistant's short Markdown answers: paragraphs, "-"/"*"/"1."
 * list items, **bold** and `code`. Everything is rendered as React text (no HTML injection).
 */
import React from "react";

function inline(text, keyBase) {
  const parts = String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**") && p.length > 4) return <strong key={`${keyBase}-${i}`}>{p.slice(2, -2)}</strong>;
    if (p.startsWith("`") && p.endsWith("`") && p.length > 2) return <code key={`${keyBase}-${i}`} className="assistant-code">{p.slice(1, -1)}</code>;
    return <React.Fragment key={`${keyBase}-${i}`}>{p}</React.Fragment>;
  });
}

export default function RichText({ text }) {
  const blocks = [];
  let list = null;
  String(text || "")
    .split(/\r?\n/)
    .forEach((raw, i) => {
      const line = raw.replace(/^#{1,6}\s+/, "").trimEnd();
      const item = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
      if (item) {
        const ordered = /^\s*\d/.test(line);
        if (!list || list.ordered !== ordered) {
          list = { ordered, items: [] };
          blocks.push(list);
        }
        list.items.push(inline(item[1], `li${i}`));
        return;
      }
      list = null;
      if (line.trim()) blocks.push({ p: inline(line, `p${i}`) });
    });

  return (
    <div className="space-y-1.5 text-sm leading-relaxed">
      {blocks.map((b, i) =>
        b.items ? (
          React.createElement(
            b.ordered ? "ol" : "ul",
            { key: i, className: `${b.ordered ? "list-decimal" : "list-disc"} pl-5 space-y-0.5` },
            b.items.map((it, j) => <li key={j}>{it}</li>)
          )
        ) : (
          <p key={i}>{b.p}</p>
        )
      )}
    </div>
  );
}
