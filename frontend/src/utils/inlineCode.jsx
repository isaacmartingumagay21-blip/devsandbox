import React from "react";

/**
 * Lightweight inline Markdown backtick (`code`) renderer.
 * Avoids heavy Markdown dependencies while eliminating raw backticks in UI copy.
 */
export function renderInlineCode(text, codeClassName = "") {
  if (text === null || text === undefined) return "";
  const str = String(text);
  if (!str.includes("`")) return str;

  const parts = str.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.length >= 2 && part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className={
            codeClassName ||
            "mx-0.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[0.9em] text-indigo-700"
          }
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}
