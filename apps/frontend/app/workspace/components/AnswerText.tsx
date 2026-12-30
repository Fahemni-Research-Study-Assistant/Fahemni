import katex from "katex";
import "katex/dist/katex.min.css";

import { answerParts } from "../math";

/** An answer of the assistant, with its LaTeX formulas drawn as math. */
export default function AnswerText({ text }: { text: string }) {
  // An Arabic answer often starts with a formula or a name in Latin letters.
  const direction = /[\u0600-\u06ff]/.test(text) ? "rtl" : "auto";
  return (
    <div dir={direction} className="whitespace-pre-wrap break-words">
      {answerParts(text).map(({ kind, value }, index) => {
        if (kind === "text") return <span key={index}>{value.replace(/^- /gm, "• ")}</span>;
        // KaTeX escapes the formula itself; one it cannot read is shown as it was written.
        const html = katex.renderToString(value, { displayMode: kind === "block", throwOnError: false, errorColor: "inherit" });
        return (
          <span key={index} dir="ltr" dangerouslySetInnerHTML={{ __html: html }}
            className={kind === "block" ? "my-1 block overflow-x-auto overflow-y-hidden py-1" : undefined} />
        );
      })}
    </div>
  );
}
