import { AudioApiError, loadPaperPassages, type AudioWrite, type PaperPassage } from './audioApi';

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
  transcript: string;
  sources: PodcastSource[];
  segments: { speaker_role: string; text: string; source_positions: number[]; evidence: { quote: string; source_position: number; page_number: number }[] }[];
  warnings: string[];
  generation: { generation_strategy: string; estimated_duration_minutes: number };
};

export async function generatePodcastScript(paperId: string, mode: PodcastMode, duration: number, signal?: AbortSignal): Promise<PodcastScript> {
  const response = await fetch(`/backend/papers/${encodeURIComponent(paperId)}/podcast-script`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode, duration_minutes: duration }), signal,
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

export function makePodcastRequest(script: PodcastScript, passages: PaperPassage[], requestKey: string): AudioWrite {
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
    request_key: requestKey, kind: 'podcast', podcast_mode: script.mode, source_kind: 'paper', text,
    sources: script.sources.map(({ page_number, source_id, start_offset, end_offset }) => ({ page_number, source_id, start_offset, end_offset })),
    generation: { podcast_script: script },
  };
}

export async function preparePodcastRequest(paperId: string, script: PodcastScript, requestKey: string, signal?: AbortSignal) {
  if (script.paper_id !== paperId) throw new Error('Podcast belongs to another paper.');
  return makePodcastRequest(script, await loadPaperPassages(paperId, signal), requestKey);
}
