// Which paper was open, and on which page, so that a refresh continues there.

const PAPER = "fahemni:last-paper";
const PAGE = "fahemni:last-page";

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Blocked storage: the paper is still in My papers.
  }
}

export const lastPaper = () => read(PAPER);

export function rememberPaper(paperId: string) {
  if (read(PAPER) !== paperId) write(PAGE, null);
  write(PAPER, paperId);
}

export function rememberPage(paperId: string, page: number) {
  if (read(PAPER) === paperId) write(PAGE, String(page));
}

export function lastPage(paperId: string): number {
  const page = Number(read(PAPER) === paperId ? read(PAGE) : null);
  return Number.isInteger(page) && page > 0 ? page : 1;
}

export function forgetLastPaper() {
  write(PAPER, null);
  write(PAGE, null);
}
