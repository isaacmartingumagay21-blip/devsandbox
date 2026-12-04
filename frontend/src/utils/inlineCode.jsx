import React from "react";

/**
 * Lightweight inline Markdown backtick (`code`) renderer.
 * Styled as crisp neutral code tokens without hue clutter.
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
            "mx-0.5 rounded border border-neutral-200 bg-neutral-100 px-1.5 py-0.5 font-mono text-[0.88em] text-neutral-900"
          }
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}
