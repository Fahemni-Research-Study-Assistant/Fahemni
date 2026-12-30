// One row per experiment, shared by the comparison table and the Excel file.

import type { Extraction, Field } from './liveApi';

export type ComparisonCell = {
  field: Field;
  // An answer about the whole paper, repeated on each of its experiments.
  wholePaper: boolean;
};

export type ComparisonRow = {
  paperId: string;
  // null: the paper has no separate experiments, or no results yet.
  experiment: number | null;
  extraction: Extraction | null;
  cells: Record<string, ComparisonCell>;
};

// The worker saves experiment results as exp<N>.<field>.
function splitFieldId(fieldId: string) {
  const match = /^exp(\d+)\.(.+)$/.exec(fieldId);

  return match
    ? { experiment: Number(match[1]), name: match[2] }
    : { experiment: null, name: fieldId };
}

// The model's experiment answer had no proof and nobody has reviewed it. With only one
// experiment, a proven answer for the whole paper may replace it. With several, it stays:
// the whole paper's model may not be the one behind this experiment's result.
function isUnproven(field: Field) {
  return field.status === 'needs_review' && field.review_state === 'unreviewed';
}

export function comparisonTable(
  paperIds: string[],
  results: Extraction[]
): { columns: string[]; rows: ComparisonRow[] } {
  const columns = [
    ...new Set(
      results.flatMap((result) =>
        result.fields.map(
          (field) => splitFieldId(field.field_id).name
        )
      )
    ),
  ].sort();

  const rows = paperIds.flatMap((paperId) => {
    const extraction =
      results.find((item) => item.paper_id === paperId) ??
      null;

    const fields = (extraction?.fields ?? []).map(
      (field) => ({ field, ...splitFieldId(field.field_id) })
    );

    const numbers = [
      ...new Set(
        fields.flatMap(({ experiment }) =>
          experiment === null ? [] : [experiment]
        )
      ),
    ].sort((a, b) => a - b);

    return (numbers.length ? numbers : [null]).map(
      (experiment): ComparisonRow => {
        const cells: ComparisonRow['cells'] = {};

        for (const item of fields) {
          if (item.experiment === experiment) {
            cells[item.name] = {
              field: item.field,
              wholePaper: false,
            };
          }
        }

        for (const { field, name, experiment: own } of fields) {
          if (own !== null || numbers.length === 0) continue;

          const current = cells[name]?.field;

          if (
            !current ||
            (numbers.length === 1 && isUnproven(current) && field.status === 'reported')
          ) {
            cells[name] = { field, wholePaper: true };
          }
        }

        return { paperId, experiment, extraction, cells };
      }
    );
  });

  return { columns, rows };
}

// The number only helps if a paper has several rows.
export function hasExperiments(rows: ComparisonRow[]): boolean {
  return rows.some(({ experiment }) => experiment !== null);
}

export const statusLabels: Record<Field['status'], string> = {
  reported: 'Found',
  not_reported: 'Not found in the paper',
  not_applicable: 'Not applicable',
  needs_review: 'Needs review',
};

const reviewLabels: Record<string, string> = {
  unreviewed: 'not checked',
  accepted: 'accepted',
  corrected: 'corrected',
};

// A doubtful answer is never shown as a value. The worker puts it in the reason, so that
// a reviewer can accept it without typing it again.
export function possibleAnswer(field: Field): string {
  if (field.status !== 'needs_review') return '';

  return /^Possible answer: "([\s\S]+)"\. Please check it: /.exec(field.reason ?? '')?.[1] ?? '';
}

export const cellColors: Record<Field['status'], string> = {
  reported: '',
  not_reported: 'text-[#687789]',
  not_applicable: 'text-[#687789]',
  needs_review: 'w-fit rounded-md bg-[#fdf1dc] px-2 py-0.5 font-medium text-[#8a5a12]',
};

export function cellValue({ field }: ComparisonCell): string {
  return field.value ?? statusLabels[field.status];
}

export function cellStatus({
  field,
  wholePaper,
}: ComparisonCell): string {
  return [
    statusLabels[field.status],
    reviewLabels[field.review_state] ?? field.review_state,
    ...(wholePaper ? ['whole paper'] : []),
  ].join(', ');
}

// The same as the table on the page: only the answers.
export function comparisonExportRows(
  columns: string[],
  rows: ComparisonRow[],
  paperName: (paperId: string) => string
): string[][] {
  const experiments = hasExperiments(rows);

  return [
    ['Paper', ...(experiments ? ['Experiment'] : []), ...columns],
    ...rows.map((row) => [
      paperName(row.paperId),
      ...(experiments ? [String(row.experiment ?? '')] : []),
      ...columns.map((column) => {
        const cell = row.cells[column];

        if (cell) return cellValue(cell);

        return row.extraction ? '' : 'No results yet';
      }),
    ]),
  ];
}
