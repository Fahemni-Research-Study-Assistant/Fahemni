import { test, expect } from './fixtures';

test('identifier lookup, availability and duplicate import preserve workspace', async ({ page }) => {
  await page.route('**/backend/papers/lookup/doi/**', route => route.fulfill({json: {title: 'Synthetic paper', authors: ['Test Author'], pdf_url: 'https://example.com/paper.pdf'}}));
  await page.route('**/backend/papers/fulltext/check', route => route.fulfill({json: {status: 'accessible'}}));
  await page.route('**/backend/papers/import', async route => {
    expect(route.request().postDataJSON()).toEqual({doi: '10.1234/test'});
    await route.fulfill({json: {paper_id: 'synthetic-paper', page_count: 2, status: 'duplicate'}});
  });
  await page.goto('/workspace');
  await page.getByText('Import research papers', {exact: true}).click();
  await page.getByLabel('DOI', {exact: true}).fill('10.1234/test');
  await page.getByRole('button', {name: 'Look up paper'}).click();
  await expect(page.getByText('Synthetic paper', {exact: true})).toBeVisible();
  await expect(page.getByText('Full-text availability: accessible')).toBeVisible();
  await page.getByRole('button', {name: 'Import paper', exact: true}).click();
  await expect(page.getByText('Already imported: synthetic-paper (2 pages)')).toBeVisible();
  await expect(page.getByText('Paper ID: synthetic-paper')).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Choose PDF folder'})).toBeVisible();
});
