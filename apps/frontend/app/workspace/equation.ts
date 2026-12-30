// Finds a numbered equation in the open PDF and cuts it out as a picture.
// The text of a PDF loses the layout of an equation; the picture is always right.

export type EquationPicture = { label: string; page: number; url: string };

/** The parts of a PDF.js text item that are used here; the origin is the bottom left of the page. */
export type TextItem = { str: string; width: number; height: number; transform: number[] };
type Line = { text: string; left: number; right: number; bottom: number; top: number };
export type Box = { left: number; right: number; bottom: number; top: number };

const LABEL = String.raw`\(?\s*(\d{1,3}(?:\.\d{1,3})?[a-z]?)(?![\w])\s*\)?`;
const ASKED = [
  // "equation 5", "eq. (6c)", "formula number 3", and Franco "mo3adla 5"
  new RegExp(String.raw`\b(?:eq(?:uation|uations|n|ns|s)?|formula|mo3adl?a|mo3adl?et)\b\.?\s*(?:number|num|no|raqam|rakam)?\.?\s*${LABEL}`, "i"),
  new RegExp(String.raw`معادل[ةه]\s*(?:رقم)?\s*${LABEL}`, "i"),
];

/** The number of the equation a question is about: "explain equation (6c)" gives "6c". */
export function askedEquation(question: string): string | null {
  // Arabic digits, as in "معادلة ٥"
  const text = question.replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)));
  for (const pattern of ASKED) {
    const match = pattern.exec(text);
    if (match) return match[1].toLowerCase();
  }
  return null;
}

/** Joins text items into lines; a wide gap (between columns, or before a label) starts a new one. */
function toLines(items: TextItem[]): Line[] {
  const rows = items
    .filter((item) => item.str.trim() && Math.abs(item.transform[1]) < 0.01) // skip rotated text
    .map(({ str, width, height, transform: [, , , size, x, y] }) => ({ str, x, y, width, height: height || Math.abs(size) }))
    .sort((a, b) => b.y - a.y || a.x - b.x);
  const lines: Line[] = [];
  let row: typeof rows = [];
  const flush = () => {
    let line: Line | null = null;
    for (const item of row.sort((a, b) => a.x - b.x)) {
      const gap = line ? item.x - line.right : 0;
      if (!line || gap > 1.1 * item.height) {
        line = { text: "", left: item.x, right: item.x, bottom: item.y, top: item.y };
        lines.push(line);
      } else if (gap > 0.15 * item.height) line.text += " ";
      line.text += item.str;
      line.right = Math.max(line.right, item.x + item.width);
      line.bottom = Math.min(line.bottom, item.y - 0.25 * item.height);
      line.top = Math.max(line.top, item.y + 0.8 * item.height);
    }
    row = [];
  };
  for (const item of rows) {
    if (row.length && row[0].y - item.y > 2) flush();
    row.push(item);
  }
  flush();
  return lines;
}

const isProse = (line: Line) => (line.text.match(/[A-Za-z\u00c0-\u024f]{3,}/g) ?? []).length >= 4;

/** Where the equation with this label is on the page, or null. */
export function equationBox(items: TextItem[], label: string, pageWidth: number): Box | null {
  const lines = toLines(items);
  // "(6)" also finds "(6a)", "(6b)" and "(6c)", which are its parts.
  const wanted = label.replace(".", "\\.");
  const find = (suffix: string) => lines.filter((line) => new RegExp(`(?:^|\\s)\\(\\s*${wanted}${suffix}\\s*\\)$`, "i").test(line.text.trim()) && !isProse(line));
  let labels = find("");
  if (!labels.length && /\d$/.test(label)) labels = find("[a-h]");
  const prose = lines.filter(isProse);
  // A label stands at the right edge of its column; "(5)" elsewhere only mentions the equation.
  const edge = (line: Line) => prose.filter((other) => Math.abs(other.right - line.right) < 6);
  labels = labels.filter((line) => edge(line).length > 0);
  if (!labels.length) return null;
  labels = labels.filter((line) => Math.abs(line.right - labels[0].right) < 6);

  const lefts = edge(labels[0]).map((line) => line.left).sort((a, b) => a - b);
  // The median ignores a heading or footnote that is wider than the column.
  const left = lefts[lefts.length >> 1];
  const right = labels[0].right;
  if (right - left < 0.2 * pageWidth) return null;

  const inColumn = prose.filter((line) => line.right > left + 5 && line.left < right - 5);
  const top = Math.max(...labels.map((line) => line.top));
  const bottom = Math.min(...labels.map((line) => line.bottom));
  // Stop halfway to the next numbered equation, unless it is one of the wanted parts.
  const others = lines.filter((line) => Math.abs(line.right - right) < 6 && /\(\d{1,3}(?:\.\d{1,3})?[a-z]?\)$/.test(line.text.trim()) && !labels.includes(line));
  const higher = others.filter((line) => line.bottom > top).map((line) => (line.bottom + top) / 2);
  const lower = others.filter((line) => line.top < bottom).map((line) => (line.top + bottom) / 2);
  const above = Math.min(...higher, ...inColumn.filter((line) => line.bottom > top - 3).map((line) => line.bottom), top + 90);
  const below = Math.max(...lower, ...inColumn.filter((line) => line.top < bottom + 3).map((line) => line.top), bottom - 90);
  return { left: left - 6, right: right + 6, bottom: Math.min(below, bottom) - 1, top: Math.max(above, top) + 1 };
}
