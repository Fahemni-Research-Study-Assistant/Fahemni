import { test as base, expect } from '@playwright/test';

// Synthetic responses exercise the browser UI without touching a live database.
export const test = base.extend<{ mockApi: void }>({
  mockApi: [async ({ page }, use) => {
    const collection = { collection_id: '00000000-0000-4000-8000-000000000026', name: 'Smoke collection', description: null };
    let created = false;
    await page.route('**/backend/**', async route => {
      const path = new URL(route.request().url()).pathname;
      const method = route.request().method();
      if (path === '/backend/health' && method === 'GET') {
        await route.fulfill({ json: { status: 'ok', service: 'test' } });
      } else if (path === '/backend/collections' && method === 'GET') {
        await route.fulfill({ json: created ? [collection] : [] });
      } else if (path === '/backend/collections' && method === 'POST') {
        created = true;
        await route.fulfill({ status: 201, json: collection });
      } else if (path === `/backend/collections/${collection.collection_id}` && method === 'GET') {
        await route.fulfill({ json: { ...collection, paper_ids: [] } });
      } else if (path === `/backend/collections/${collection.collection_id}/extractions` && method === 'GET') {
        await route.fulfill({ json: [] });
      } else {
        await route.fulfill({ status: 501, json: { detail: 'Unmocked browser test API request' } });
      }
    });
    await use();
  }, { auto: true }],
});
export { expect };
