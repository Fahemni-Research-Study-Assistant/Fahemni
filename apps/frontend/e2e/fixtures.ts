import { test as base, expect } from '@playwright/test';

// Synthetic responses exercise the browser UI without touching a live database.
export const test = base.extend<{ signedIn: boolean; mockApi: void }>({
  signedIn: [true, { option: true }],
  mockApi: [async ({ page, signedIn }, use) => {
    const collection = { collection_id: '00000000-0000-4000-8000-000000000026', name: 'Smoke collection', description: null };
    let created = false;
    let account = signedIn ? { email: 'student@example.com', name: 'Test Student' } : null;
    await page.route('**/backend/**', async route => {
      const path = new URL(route.request().url()).pathname;
      const method = route.request().method();
      if (path === '/backend/health' && method === 'GET') {
        await route.fulfill({ json: { status: 'ok', service: 'test' } });
      } else if (path === '/backend/auth/me' && method === 'GET') {
        await route.fulfill(account ? { json: account } : { status: 401, json: { detail: 'Please sign in.' } });
      } else if (path === '/backend/auth/register' && method === 'POST') {
        if (route.request().postDataJSON().email === 'taken@gmail.com') {
          await route.fulfill({ status: 409, json: { detail: 'This email already has an account. Sign in instead.' } });
          return;
        }
        account = { email: route.request().postDataJSON().email, name: route.request().postDataJSON().name };
        await route.fulfill({ status: 201, json: account });
      } else if (path === '/backend/auth/login' && method === 'POST') {
        await route.fulfill({ status: 401, json: { detail: 'The email or the password is wrong.' } });
      } else if (path === '/backend/auth/logout' && method === 'POST') {
        account = null;
        await route.fulfill({ status: 204 });
      } else if (path === '/backend/papers' && method === 'GET') {
        await route.fulfill({ json: { total: 0, papers: [] } });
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
