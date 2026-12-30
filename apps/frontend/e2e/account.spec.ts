import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures';

test.describe('signed out', () => {
  test.use({ signedIn: false });

  test('every page leads to the sign-in page, which is accessible', async ({ page }) => {
    for (const path of ['/', '/workspace', '/collections']) {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login$/);
    }
    await expect(page.getByRole('heading', { level: 1, name: 'Welcome back' })).toBeVisible();
    await page.getByRole('button', { name: 'Create an account' }).click();
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
    expect(result.violations.map(v => v.id)).toEqual([]);
  });

  test('a typo in the email is caught before it makes a second account', async ({ page }) => {
    await page.goto('/login');
    await page.getByRole('button', { name: 'Create an account' }).click();
    await page.getByLabel('Name').fill('Rama');
    await page.getByLabel('Email').fill('taken@gmial.com');
    await page.getByLabel('Password', { exact: true }).fill('long enough');
    await page.getByLabel('Password again').fill('long enough');
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByText('Is your email right?')).toBeVisible();
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
    expect(result.violations.map(v => v.id)).toEqual([]);
    await page.getByRole('button', { name: 'Use taken@gmail.com' }).click();
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByText('This email already has an account.')).toBeVisible();
    // An unusual address that is right is accepted the second time.
    await page.getByLabel('Email').fill('real@gmial.com');
    await page.getByRole('button', { name: 'Create account' }).click();
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test('a wrong password is explained, and a new account opens the app until sign out', async ({ page }) => {
    await page.goto('/login');
    await page.getByLabel('Email').fill('student@example.com');
    await page.getByLabel('Password').fill('wrong');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page.getByText('The email or the password is wrong.')).toBeVisible();

    await page.getByRole('button', { name: 'Create an account' }).click();
    await page.getByLabel('Name').fill('Rama');
    await page.getByLabel('Password', { exact: true }).fill('long enough');
    await page.getByLabel('Password again').fill('different');
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByText('The two passwords are not the same.')).toBeVisible();
    await page.getByLabel('Password again').fill('long enough');
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole('banner').getByText('Rama')).toBeVisible();

    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/\/login$/);
  });
});

test('a saved paper opens again, and a refresh keeps the paper and the page', async ({ page }) => {
  // Two empty pages are enough for the reader.
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>',
    ...[1, 2].map(() => '<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]>>')];
  let pdf = '%PDF-1.4\n';
  const offsets = objects.map((body, index) => { const at = pdf.length; pdf += `${index + 1} 0 obj${body}endobj\n`; return at; });
  const start = pdf.length;
  pdf += `xref\n0 5\n0000000000 65535 f \n${offsets.map(at => `${String(at).padStart(10, '0')} 00000 n \n`).join('')}trailer<</Size 5/Root 1 0 R>>\nstartxref\n${start}\n%%EOF`;
  const paper = { paper_id: 'p1', filename: 'my-study.pdf', title: null, page_count: 2, created_at: '2026-12-30T10:00:00Z', has_file: true };
  const old = { ...paper, paper_id: 'p2', filename: 'older.pdf', has_file: false };
  await page.route(url => url.pathname === '/backend/papers', route => route.fulfill({ json: { total: 2, papers: [paper, old] } }));
  for (const each of [paper, old]) await page.route(`**/backend/papers/${each.paper_id}`, route => route.fulfill({ json: { ...each, passages: [] } }));
  await page.route('**/backend/papers/p1/file', route => route.fulfill({ contentType: 'application/pdf', body: Buffer.from(pdf) }));
  await page.route('**/backend/papers/p2/file', route => route.fulfill({ status: 404, json: { detail: 'Not saved' } }));
  await page.route('**/backend/papers/*/notes**', route => route.fulfill({ json: [] }));
  await page.route('**/backend/papers/*/saved-chat', route => route.fulfill({ json: { messages: [
    { id: 0, question: 'Asked before', answer: { kind: 'paper', answered: true, text: 'Answered before', sources: [], equations: [] } }] } }));

  await page.goto('/workspace');
  await page.getByRole('list', { name: 'Saved papers' }).getByRole('button', { name: /^my-study\.pdf/ }).click();
  await expect(page.getByLabel('Page 1 of 2')).toBeVisible();
  await expect(page.getByText('Answered before')).toBeVisible();
  await page.getByRole('button', { name: 'Next page' }).click();
  await page.reload();
  await expect(page.getByLabel('Page 2 of 2')).toBeVisible();
  await expect(page.getByText('Answered before')).toBeVisible();

  await page.getByRole('button', { name: 'My papers' }).click();
  await page.getByRole('button', { name: /^older\.pdf/ }).click();
  await expect(page.getByText('This PDF is not saved yet')).toBeVisible();
});

test('a paper is deleted only after a confirmation that names what is lost', async ({ page }) => {
  const paper = { paper_id: 'p1', filename: 'my-study.pdf', title: null, page_count: 2, created_at: '2026-12-30T10:00:00Z', has_file: false };
  let papers = [paper];
  let deletions = 0;
  await page.route(url => url.pathname === '/backend/papers', route => route.fulfill({ json: { total: papers.length, papers } }));
  await page.route('**/backend/papers/p1', async route => {
    if (route.request().method() !== 'DELETE') return route.fulfill({ json: { ...paper, passages: [] } });
    deletions += 1;
    papers = [];
    await route.fulfill({ status: 204 });
  });
  await page.route('**/backend/papers/p1/collections', route => route.fulfill({ json: ['Leaf papers'] }));
  await page.route('**/backend/papers/p1/file', route => route.fulfill({ status: 404, json: {} }));
  await page.route('**/backend/papers/p1/notes**', route => route.fulfill({ json: [] }));
  await page.route('**/backend/papers/p1/saved-chat', route => route.fulfill({ json: { messages: [] } }));

  await page.goto('/workspace');
  await page.getByRole('button', { name: /^my-study\.pdf/ }).click();
  await expect(page.getByText('This PDF is not saved yet')).toBeVisible();
  await page.getByRole('button', { name: 'My papers' }).click();
  await page.getByRole('button', { name: 'Delete my-study.pdf' }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete "my-study.pdf"?' });
  await expect(dialog).toContainText('Leaf papers');
  // Half-transparent text fails the contrast check, so wait until the dialog has faded in.
  await dialog.evaluate(element => Promise.all(element.getAnimations({ subtree: true }).map(animation => animation.finished)));
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  expect(result.violations.map(v => v.id)).toEqual([]);
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog).toHaveCount(0);
  expect(deletions).toBe(0);

  await page.getByRole('button', { name: 'Delete my-study.pdf' }).click();
  await dialog.getByRole('button', { name: 'Delete paper' }).click();
  await expect(page.getByText('"my-study.pdf" was deleted.')).toBeVisible();
  expect(deletions).toBe(1);
  await expect(page.getByText('Your document will appear here')).toBeVisible(); // it was the open paper
  await page.reload();
  await page.getByRole('button', { name: 'My papers' }).click();
  await expect(page.getByText('No papers yet.')).toBeVisible();
});
