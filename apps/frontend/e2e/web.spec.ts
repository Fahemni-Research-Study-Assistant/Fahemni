import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures';

const routes = [
  { path: '/', heading: /Understand research papers/i },
  { path: '/workspace', heading: 'Study Workspace' },
  { path: '/collections', heading: 'Comparison' },
];

for (const { path, heading } of routes) {
  test(`accessibility: ${path}`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    const result = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
      .analyze();
    expect(result.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.map(n => n.target) }))).toEqual([]);
  });

  test(`keyboard skip navigation: ${path}`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    await page.keyboard.press('Tab');
    const skip = page.getByRole('link', { name: 'Skip to main content' });
    await expect(skip).toBeFocused();
    await expect(skip).toBeInViewport();
    await expect(skip).toHaveCSS('clip-path', 'none');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('main')).toBeFocused();
    await page.keyboard.press('Tab');
    expect(await page.evaluate(() => document.querySelector('main')?.contains(document.activeElement))).toBe(true);
  });
}

for (const [width, height] of [[1440, 900], [768, 1024], [390, 844], [320, 568]]) {
  test(`responsive: ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    for (const { path, heading } of routes) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, `Document overflow on ${path}`).toBeLessThanOrEqual(1);
    }
  });
}

test('keyboard workspace resizing and panel toggle', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/workspace');
  const divider = page.getByRole('separator', { name: 'Resize PDF reader and AI panel' });
  await divider.focus();
  await divider.press('ArrowLeft');
  await expect(divider).toHaveAttribute('aria-valuenow', '400');
  await divider.press('ArrowRight');
  await expect(divider).toHaveAttribute('aria-valuenow', '380');
  const collapse = page.getByRole('button', { name: 'Shrink study panel' });
  await collapse.focus();
  await collapse.press('Enter');
  const expand = page.getByRole('button', { name: 'Expand study panel' });
  await expect(expand).toHaveAttribute('aria-expanded', 'false');
  await expand.press('Enter');
  await expect(collapse).toHaveAttribute('aria-expanded', 'true');
});

test('home tells when the service is down', async ({ page }) => {
  await page.route('**/backend/health', route => route.fulfill({ status: 503, json: {} }));
  await page.goto('/');
  await expect(page.getByRole('main').getByRole('alert')).toContainText('not answering');
});

test('navigation and invalid PDF feedback', async ({ page }) => {
  const health = page.waitForResponse('**/backend/health');
  await page.goto('/');
  await health;
  await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Compare papers' })).toHaveAttribute('href', '/collections');
  await page.getByRole('link', { name: 'Study a paper' }).click();
  await expect(page).toHaveURL(/\/workspace$/);
  await page.getByLabel('Upload a PDF document').setInputFiles({ name: 'invalid.txt', mimeType: 'text/plain', buffer: Buffer.from('synthetic') });
  await expect(page.getByRole('alert').filter({ hasText: 'Invalid file type' })).toBeVisible();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Comparison' }).click();
  await expect(page).toHaveURL(/\/collections$/);
});

test('collection creation through browser with synthetic API', async ({ page }) => {
  await page.goto('/collections');
  await page.getByLabel('New collection name').fill('Smoke collection');
  const request = page.waitForRequest(r => r.method() === 'POST' && new URL(r.url()).pathname === '/backend/collections');
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  expect((await request).postDataJSON()).toEqual({ name: 'Smoke collection' });
  await expect(page.getByLabel('Active collection')).toHaveValue('00000000-0000-4000-8000-000000000026');
});

test('API failure is announced and refresh recovers', async ({ page }) => {
  const collectionsUrl = (url: URL) => url.pathname === '/backend/collections';
  // Fail every initial list request, including React's development-mode retries.
  await page.route(collectionsUrl, async route => {
    if (route.request().method() !== 'GET') return route.fallback();
    await route.fulfill({ status: 503, json: { detail: 'Synthetic service unavailable' } });
  });
  await page.goto('/collections');
  const error = page.getByRole('main').getByRole('alert');
  await expect(error).toHaveText('Synthetic service unavailable');
  await page.unroute(collectionsUrl);
  const recovered = page.waitForResponse(response =>
    collectionsUrl(new URL(response.url())) && response.request().method() === 'GET' && response.ok()
  );
  await page.reload();
  await recovered;
  await expect(page.getByLabel('New collection name')).toBeVisible();
  await expect(error).toHaveCount(0);
});

test('study tools are tabs, and each keeps its work while another is shown', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/workspace');
  const tab = (name: string) => page.getByRole('tab', { name });
  await expect(tab('Chat')).toHaveAttribute('aria-selected', 'true');
  await page.getByLabel('Your question').fill('Half a question');
  await tab('Audio').click();
  await expect(page.getByText('Open a paper to listen to it.')).toBeVisible();
  await expect(page.getByLabel('Your question')).toBeHidden();
  await tab('Audio').press('ArrowRight');
  await expect(tab('Chat')).toBeFocused();
  await expect(page.getByLabel('Your question')).toHaveValue('Half a question');
  // Everything fits on one screen: the page itself does not scroll.
  expect(await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)).toBeLessThanOrEqual(0);
});

test('a menu of the top bar closes with Escape or a click outside', async ({ page }) => {
  await page.goto('/workspace');
  const button = page.getByRole('button', { name: 'Import', exact: true });
  const folder = page.getByRole('button', { name: 'Choose PDF folder' });
  await button.click();
  await expect(folder).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(folder).toBeHidden();
  await expect(button).toBeFocused();
  await button.click();
  await page.getByLabel('Your question').click();
  await expect(folder).toBeHidden();
});
