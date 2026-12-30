
// Match browser-selected PDF text against the exact stored paper text.
// Backend offsets use Unicode code points, not JavaScript UTF-16 units.

import {
  loadPaperPassages,
  resolveAudioSource,
  type AudioSourceRequest,
  type PaperPassage,
  type ResolvedAudioSource,
} from "./audioApi";

export type AudioSelection = {
  paperId: string;
  pageNumber: number;
  text: string;
  kind: "selection" | "section";
};

type NormalizedText = {
  characters: string[];
  starts: number[];
  ends: number[];
};

function normalizeWithOffsets(
  text: string
): NormalizedText {
  const original = Array.from(text);

  const characters: string[] = [];
  const starts: number[] = [];
  const ends: number[] = [];

  for (let index = 0; index < original.length; index++) {
    const character = original[index];

    if (/\s/u.test(character)) {
      if (characters.length === 0) continue;

      if (characters[characters.length - 1] === " ") {
        ends[ends.length - 1] = index + 1;
        continue;
      }

      characters.push(" ");
      starts.push(index);
      ends.push(index + 1);
      continue;
    }

    characters.push(character);
    starts.push(index);
    ends.push(index + 1);
  }

  if (characters[characters.length - 1] === " ") {
    characters.pop();
    starts.pop();
    ends.pop();
  }

  return { characters, starts, ends };
}

type Offsets = {
  start_offset: number;
  end_offset: number;
};

function findMatches(
  storedText: string,
  selectedText: string
): Offsets[] {
  const stored = normalizeWithOffsets(storedText);

  const selected =
    normalizeWithOffsets(selectedText).characters;

  if (selected.length === 0) {
    throw new Error("Select some readable PDF text first.");
  }

  const matches: number[] = [];

  for (
    let index = 0;
    index <= stored.characters.length - selected.length;
    index++
  ) {
    let matched = true;

    for (
      let position = 0;
      position < selected.length;
      position++
    ) {
      if (
        stored.characters[index + position] !==
        selected[position]
      ) {
        matched = false;
        break;
      }
    }

    if (matched) {
      matches.push(index);
    }
  }

  if (matches.length === 0) {
    throw new Error(
      "The selected text could not be matched to the stored PDF. Select a smaller passage and try again."
    );
  }

  return matches.map((start) => ({
    start_offset: stored.starts[start],
    end_offset: stored.ends[start + selected.length - 1],
  }));
}

export function findSelectionOffsets(
  storedText: string,
  selectedText: string
): Offsets {
  const matches = findMatches(storedText, selectedText);

  if (matches.length > 1) {
    throw new Error(
      "The selected text occurs more than once on this page. Select a longer, unique passage."
    );
  }

  return matches[0];
}

// "2.1 " or "IV. " before a title that was selected without its number.
const headingNumber = /^\s*(?:(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+)?$/u;

// Find the line whose heading was selected. The word may also occur in ordinary
// sentences, so only matches at the start of a line count. The server decides
// whether that line is a heading.
function findHeadingOffset(
  storedText: string,
  selectedText: string
): number {
  const original = Array.from(storedText);

  const lines = findMatches(storedText, selectedText).flatMap(
    ({ start_offset, end_offset }) => {
      let lineStart = start_offset;

      while (lineStart > 0 && !/[\n\r]/u.test(original[lineStart - 1])) {
        lineStart--;
      }

      const before = original.slice(lineStart, start_offset).join("");

      if (!headingNumber.test(before)) return [];

      const indent = before.length - before.trimStart().length;
      const next = original
        .slice(end_offset)
        .find((character) => /[\n\r]|\S/u.test(character));

      return [
        {
          offset: before.trim() ? lineStart + indent : start_offset,
          wholeLine: next === undefined || /[\n\r]/u.test(next),
        },
      ];
    }
  );

  if (lines.length === 0) {
    throw new Error(
      "Select the section heading from its beginning, or use Read selection instead."
    );
  }

  const alone = lines.filter((line) => line.wholeLine);
  const candidates = alone.length > 0 ? alone : lines;

  if (candidates.length > 1) {
    throw new Error(
      "This heading occurs more than once on this page. Select it together with its number."
    );
  }

  return candidates[0].offset;
}

export function buildAudioSourceRequest(
  passages: PaperPassage[],
  selection: AudioSelection
): AudioSourceRequest {
  const pages = passages.filter(
    (page) =>
      page.page_number === selection.pageNumber
  );

  if (pages.length !== 1) {
    throw new Error(
      "The selected PDF page is unavailable or ambiguous."
    );
  }

  const page = pages[0];

  if (selection.kind === "selection") {
    return {
      kind: "selection",
      page_number: selection.pageNumber,
      ...findSelectionOffsets(page.text, selection.text),
    };
  }

  return {
    kind: "section",
    page_number: selection.pageNumber,
    heading_offset: findHeadingOffset(page.text, selection.text),
  };
}

export async function resolvePdfAudioSelection(
  selection: AudioSelection,
  signal?: AbortSignal
): Promise<ResolvedAudioSource> {
  const passages = await loadPaperPassages(
    selection.paperId,
    signal
  );

  const request = buildAudioSourceRequest(
    passages,
    selection
  );

  const source = await resolveAudioSource(
    selection.paperId,
    request,
    signal
  );

  if (
    !source.text.trim() ||
    source.sources.length === 0
  ) {
    throw new Error(
      "The selected audio source has no readable text."
    );
  }

  if (
    Array.from(source.text).length > 200000 ||
    source.sources.length > 500
  ) {
    throw new Error(
      "The selected audio source is too large."
    );
  }

  return source;
}
