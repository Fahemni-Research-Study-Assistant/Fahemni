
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

export function findSelectionOffsets(
  storedText: string,
  selectedText: string
): {
  start_offset: number;
  end_offset: number;
} {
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

      if (matches.length > 1) break;
    }
  }

  if (matches.length === 0) {
    throw new Error(
      "The selected text could not be matched to the stored PDF. Select a smaller passage and try again."
    );
  }

  if (matches.length > 1) {
    throw new Error(
      "The selected text occurs more than once on this page. Select a longer, unique passage."
    );
  }

  const start = matches[0];
  const end = start + selected.length - 1;

  return {
    start_offset: stored.starts[start],
    end_offset: stored.ends[end],
  };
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

  const offsets = findSelectionOffsets(
    page.text,
    selection.text
  );

  if (selection.kind === "selection") {
    return {
      kind: "selection",
      page_number: selection.pageNumber,
      ...offsets,
    };
  }

  const original = Array.from(page.text);

  const heading = original
    .slice(offsets.start_offset, offsets.end_offset)
    .join("");

  if (!/^\d+(?:\.\d+)*\.?\s+\S/u.test(heading)) {
    throw new Error(
      "Select a numbered section heading, such as 1. Introduction."
    );
  }

  // A section heading must begin on its own stored line.
  const before = original
    .slice(0, offsets.start_offset)
    .join("");

  const previousLineBreak = Math.max(
    before.lastIndexOf("\n"),
    before.lastIndexOf("\r")
  );

  if (before.slice(previousLineBreak + 1).trim()) {
    throw new Error(
      "Select the section heading from its beginning."
    );
  }

  return {
    kind: "section",
    page_number: selection.pageNumber,
    heading_offset: offsets.start_offset,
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
