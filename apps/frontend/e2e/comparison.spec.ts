import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures';

const collection = { collection_id: 'c1', name: 'Leaf papers', description: null };
const papers = ['one.pdf', 'two.pdf', 'three.pdf'].map((filename, i) => ({
  paper_id: `p${i + 1}`, filename, title: null, page_count: 2, created_at: '2026-12-30T10:00:00Z', has_file: true,
  passages: [{ passage_id: `s${i + 1}`, page_number: 1, passage_number: 1, text: 'The test accuracy   was 98.66 percent.' }],
}));
const field = { field_record_id: 'f1', field_id: 'accuracy', status: 'reported', value: '97%', reason: null, version: 1, review_state: 'unreviewed',
  evidence: [{ paper_id: 'p1', passage_id: 's1', page: 1, quote: 'The test accuracy' }] };

test.beforeEach(async ({ page }) => {
  let members = ['p1', 'p2'];
  await page.route(url => url.pathname === '/backend/collections', route => route.fulfill({ json: [collection] }));
  await page.route(url => url.pathname === '/backend/papers', route => route.fulfill({ json: { total: 3, papers } }));
  for (const paper of papers) await page.route(`**/backend/papers/${paper.paper_id}`, route => route.fulfill({ json: paper }));
  await page.route('**/backend/collections/c1', route => route.fulfill({ json: { ...collection, paper_ids: members } }));
  await page.route('**/backend/collections/c1/papers', async route => {
    members = [...members, ...route.request().postDataJSON().paper_ids];
    await route.fulfill({ json: { ...collection, paper_ids: members } });
  });
  await page.route('**/backend/collections/c1/extractions**', route => route.fulfill({ json: [{ extraction_id: 'e1', paper_id: 'p1', fields: [field] }] }));
});

test('a saved paper is added to the comparison by its name', async ({ page }) => {
  await page.goto('/collections');
  await expect(page.getByLabel('Active collection')).toHaveValue('c1');
  await page.getByText('Add from My papers').click();
  const saved = page.getByLabel('Saved paper');
  await expect(saved.getByRole('option')).toHaveText(['Choose a paper', 'three.pdf']);
  await saved.selectOption({ label: 'three.pdf' });
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Papers (3)' })).toBeVisible();
  await expect(page.getByText('All your saved papers are already here.')).toBeVisible();
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  expect(result.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target) }))).toEqual([]);
});

test('an answer is corrected with a page and a sentence, without any ID', async ({ page }) => {
  let sent: { value: string; evidence: unknown } | null = null;
  await page.route('**/backend/extractions/e1/fields/f1', async route => {
    sent = route.request().postDataJSON();
    await route.fulfill({ json: field });
  });
  await page.route('**/backend/extractions/e1/fields/f1/history**', route => route.fulfill({ json: [
    { version: 1, after: { status: 'reported', value: '97%' }, change_reason: 'Checked by hand', created_at: '2026-12-30T10:00:00Z' }] }));

  await page.goto('/collections');
  await page.getByRole('button', { name: 'Evidence' }).click();
  await page.getByRole('button', { name: 'Correct', exact: true }).click();
  await page.getByRole('button', { name: 'Show earlier changes' }).click();
  await expect(page.getByRole('list', { name: 'Earlier changes' })).toContainText('Checked by hand');

  await page.getByLabel(/^Answer/).fill('98.66%');
  const sentence = page.getByLabel('Sentence, copied exactly from the paper');
  await sentence.fill('This is not in the paper');
  await page.getByLabel('Why is this right?').fill('The paper says so');
  await page.getByLabel('I checked that the paper supports this answer.').check();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('This sentence was not found on page 1.')).toBeVisible();
  expect(sent).toBeNull();

  await sentence.fill('accuracy was 98.66 percent');
  await page.getByLabel('I checked that the paper supports this answer.').check();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(sentence).toHaveCount(0);
  expect(sent).toMatchObject({ value: '98.66%', evidence: [{ paper_id: 'p1', passage_id: 's1', page: 1, quote: 'accuracy was 98.66 percent' }] });
});

test('Resume is offered only when no paper is being read', async ({ page }) => {
  let started = 1;
  let runs = 0;
  await page.addInitScript(() => localStorage.setItem('fahemni:collection-batch:c1', 'b1'));
  await page.route('**/backend/collections/c1/batches/b1', route => route.fulfill({ json: {
    batch_id: 'b1', total: 2, counts: { queued: 2 - started, started, finished: 0, failed: 0 },
    jobs: ['p1', 'p2'].map((paper_id, i) => ({ job_id: `j${i}`, paper_id, status: i < started ? 'started' : 'queued', revision: 1, error_message: null })) } }));
  await page.route('**/backend/collections/c1/batches/b1/run', async route => {
    runs++;
    await route.fulfill({ json: { enqueued: ['j0', 'j1'], rq_job_ids: ['r0', 'r1'] } });
  });

  await page.goto('/collections');
  const resume = page.getByRole('button', { name: 'Resume extraction' });
  await expect(page.getByText('one.pdf: Reading')).toBeVisible();
  await expect(resume).toHaveCount(0);

  started = 0;
  await page.reload();
  await expect(page.getByText('one.pdf: Waiting')).toBeVisible();
  await resume.click();
  await expect(page.getByText('Extraction started for 2 paper(s).')).toBeVisible();
  expect(runs).toBe(1);
});

test('Stop asks first, then only the paper being read goes on', async ({ page }) => {
  let started = 1;
  let queued = 1;
  let stops = 0;
  await page.addInitScript(() => { if (!sessionStorage.getItem('seen')) localStorage.setItem('fahemni:collection-batch:c1', 'b1'); sessionStorage.setItem('seen', '1'); });
  await page.route('**/backend/collections/c1/batches/b1', route => started + queued === 0
    ? route.fulfill({ status: 404, json: { detail: 'Record not found.' } })
    : route.fulfill({ json: {
      batch_id: 'b1', total: started + queued, counts: { queued, started, finished: 0, failed: 0 },
      jobs: ['p1', 'p2'].slice(0, started + queued).map((paper_id, i) => ({ job_id: `j${i}`, paper_id, status: i < started ? 'started' : 'queued', revision: 1, error_message: null })) } }));
  await page.route('**/backend/collections/c1/batches/b1/stop', async route => {
    stops++;
    const cancelled = ['p1', 'p2'].slice(started, started + queued);
    queued = 0;
    await route.fulfill({ json: { batch_id: 'b1', cancelled } });
  });

  await page.goto('/collections');
  const stop = page.getByRole('main').getByRole('button', { name: 'Stop extraction' });
  await stop.click();
  const dialog = page.getByRole('dialog', { name: 'Stop the extraction?' });
  await expect(dialog).toContainText('The paper being read now will finish.');
  await dialog.getByRole('button', { name: 'Keep reading' }).click();
  await expect(dialog).toHaveCount(0);
  expect(stops).toBe(0);

  await stop.click();
  await dialog.getByRole('button', { name: 'Stop extraction' }).click();
  await expect(page.getByText('Stopped. 1 paper(s) will not be read.')).toBeVisible();
  await expect(page.getByText('two.pdf: Waiting')).toHaveCount(0);
  await expect(page.getByText('one.pdf: Reading')).toBeVisible();
  await expect(stop).toHaveCount(0);

  // Nothing was read yet: the form comes back.
  started = 0;
  queued = 2;
  await page.reload();
  await stop.click();
  await dialog.getByRole('button', { name: 'Stop extraction' }).click();
  await expect(page.getByText('Stopped. 2 paper(s) will not be read.')).toBeVisible();
  await expect(page.getByLabel('Column 1 name')).toBeVisible();
  await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
  expect(stops).toBe(2);
});
