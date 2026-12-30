import { AudioApiError, loadPaperPassages, type AudioSource, type AudioSourceKind, type AudioWrite, type PaperPassage } from './audioApi';

export const podcastModes = {
  two_host: 'Two hosts',
  interview: 'Interview',
  lecture: 'Lecture',
} as const;
export type PodcastMode = keyof typeof podcastModes;

type PodcastSource = {
  position: number; passage_id: string; page_number: number; source_id: string;
  start_offset: number; end_offset: number;
};

export type PodcastScript = {
  paper_id: string;
  mode: PodcastMode;
  title: string;
  section?: string | null;
  transcript: string;
  sources: PodcastSource[];
  segments: { speaker_role: string; text: string; source_positions: number[]; evidence: { quote: string; source_position: number; page_number: number }[] }[];
  warnings: string[];
  generation: { generation_strategy: string; estimated_duration_minutes: number; copied_share?: number | null };
};

export const speakerNames: Record<string, string> = {
  host_a: 'Host A', host_b: 'Host B', host: 'Host', guest: 'Guest', narrator: 'Lecturer',
};

/** Who speaks a transcript segment, or null when the text already says it ("Host A. ..."). */
export function segmentSpeaker(script: PodcastScript | undefined, segmentCount: number, index: number, text: string): string | null {
  if (!script || script.segments.length !== segmentCount) return null;
  const name = speakerNames[script.segments[index].speaker_role];
  return !name || text.startsWith(`${name}. `) ? null : name;
}

/** One honest line about how the script was written. */
export function describeScript(script: PodcastScript): string {
  const { generation_strategy: strategy, copied_share: copied } = script.generation;
  const how = strategy === 'extractive_fallback'
    ? "Reads the paper's own sentences (the AI could not write a script)"
    : strategy === 'mixed'
      ? 'Explained by AI; some parts read the paper\'s own words'
      : 'Explained by AI';
  return copied == null ? how : `${how} · ${Math.round(copied * 100)}% word for word from the paper`;
}

export type PodcastAnswer = { answered: boolean; answer: string; sources: { page_number: number; quote: string }[] };

export async function askHosts(audioId: string, question: string, positionMs: number, signal?: AbortSignal): Promise<PodcastAnswer> {
  const response = await fetch(`/backend/audio-records/${encodeURIComponent(audioId)}/ask`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, position_ms: Math.max(0, Math.round(positionMs)) }), signal,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || typeof data?.answer !== 'string') {
    throw new AudioApiError(typeof data?.detail === 'string' ? data.detail : `The hosts could not answer (HTTP ${response.status}).`, response.status);
  }
  return data;
}

/** One part of the paper to talk about. Without it, the podcast is about the whole paper. */
export type PodcastPart = { kind: Exclude<AudioSourceKind, 'paper'>; title: string; sources: AudioSource[] };

export async function generatePodcastScript(paperId: string, mode: PodcastMode, duration: number, signal?: AbortSignal, part?: PodcastPart): Promise<PodcastScript> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}/podcast-script`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      mode, duration_minutes: duration,
      ...(part ? { sources: part.sources, section: Array.from(part.title).slice(0, 120).join('') } : {}),
    }), signal,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new AudioApiError(typeof data?.detail === 'string' ? data.detail : `Podcast script generation failed (HTTP ${response.status}).`, response.status);
  }
  const script: PodcastScript = await response.json();
  if (script.paper_id !== paperId || script.mode !== mode || !script.sources.length || !script.segments.length) {
    throw new Error('The podcast script does not match the selected paper and mode.');
  }
  return script;
}

export function makePodcastRequest(script: PodcastScript, passages: PaperPassage[], requestKey: string, sourceKind: AudioSourceKind = 'paper'): AudioWrite {
  const text = script.sources.map((source, index) => {
    const matches = passages.filter(page => page.page_number === source.page_number && page.source_id === source.source_id);
    if (source.position !== index || matches.length !== 1) throw new Error('Podcast source no longer matches the stored paper.');
    const chars = Array.from(matches[0].text);
    if (!Number.isInteger(source.start_offset) || !Number.isInteger(source.end_offset) ||
        source.start_offset < 0 || source.end_offset <= source.start_offset || source.end_offset > chars.length) {
      throw new Error('Podcast source offsets are invalid.');
    }
    return chars.slice(source.start_offset, source.end_offset).join('');
  }).join('\n');
  if (!text.trim() || Array.from(text).length > 200000) throw new Error('Podcast sources exceed the audio input limit or are empty.');
  return {
    request_key: requestKey, kind: 'podcast', podcast_mode: script.mode, source_kind: sourceKind, text,
    sources: script.sources.map(({ page_number, source_id, start_offset, end_offset }) => ({ page_number, source_id, start_offset, end_offset })),
    generation: { podcast_script: script },
  };
}

export async function preparePodcastRequest(paperId: string, script: PodcastScript, requestKey: string, signal?: AbortSignal, sourceKind: AudioSourceKind = 'paper') {
  if (script.paper_id !== paperId) throw new Error('Podcast belongs to another paper.');
  return makePodcastRequest(script, await loadPaperPassages(paperId, signal), requestKey, sourceKind);
}
