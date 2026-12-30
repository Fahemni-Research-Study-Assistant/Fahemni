// Splits an answer into text and LaTeX formulas, so that formulas are drawn as real math.

export type AnswerPart = { kind: "text" | "inline" | "block"; value: string };

const FORMULA = new RegExp([
  String.raw`\$\$([\s\S]+?)\$\$`,
  String.raw`\\\[([\s\S]+?)\\\]`,
  String.raw`\\\(([\s\S]+?)\\\)`,
  // "$5 and $10" is money: no space inside the dollar signs and no digit after them.
  String.raw`(?<![\\$])\$(?![\s$])((?:\\.|[^$\\\n])+?)(?<!\s)\$(?!\d)`,
  // "$ \rho $" has spaces, but the backslash shows that it is a formula.
  String.raw`(?<![\\$])\$[ \t]+([^$\n]*\\[a-zA-Z][^$\n]*?)[ \t]+\$`,
].join("|"), "g");

export function answerParts(text: string): AnswerPart[] {
  const parts: AnswerPart[] = [];
  let end = 0;
  for (const match of text.matchAll(FORMULA)) {
    const block = match[1] ?? match[2];
    // A formula on its own line already stands apart; its line breaks would add empty lines.
    let before = text.slice(end, match.index);
    if (block !== undefined) before = before.replace(/\s+$/, "");
    if (end > 0 && parts.at(-1)?.kind === "block") before = before.replace(/^\s+/, "");
    if (before) parts.push({ kind: "text", value: before });
    parts.push({ kind: block === undefined ? "inline" : "block", value: (block ?? match[3] ?? match[4] ?? match[5]).trim() });
    end = match.index + match[0].length;
  }
  let rest = text.slice(end);
  if (parts.at(-1)?.kind === "block") rest = rest.replace(/^\s+/, "");
  if (rest) parts.push({ kind: "text", value: rest });
  return parts;
}
