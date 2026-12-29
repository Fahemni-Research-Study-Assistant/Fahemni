import { test, expect } from './fixtures';

const validAnswer = {
  mode: 'general_knowledge',
  answer: 'Supervised learning uses labeled training examples.',
  citations: [],
  model_name: 'synthetic-test-model',
};

test('general study works without an uploaded paper', async ({ page }) => {
  await page.route('**/backend/study/ask', async route => {
    expect(route.request().method()).toBe('POST');

    expect(route.request().postDataJSON()).toEqual({
      question: 'What is supervised learning?',
    });

    await route.fulfill({ json: validAnswer });
  });

  await page.goto('/workspace');

  await page.getByLabel('Your question')
    .fill('What is supervised learning?');

  await page.getByLabel('Your question').press('Enter');

  const answer = page.getByRole('log', {
    name: 'Conversation',
  });

  await expect(answer).toContainText(validAnswer.answer);
  await expect(answer).toContainText('General knowledge');
});

test('unavailable model supports retry', async ({ page }) => {
  let requests = 0;

  await page.route('**/backend/study/ask', async route => {
    requests += 1;

    if (requests === 1) {
      await route.fulfill({
        status: 503,
        json: { detail: 'Synthetic unavailable model' },
      });
    } else {
      await route.fulfill({ json: validAnswer });
    }
  });

  await page.goto('/workspace');

  await page.getByLabel('Your question')
    .fill('Explain supervised learning.');

  await page.getByLabel('Your question').press('Enter');

  await expect(page.getByRole('alert').filter({
    hasText: 'The language model is unavailable',
  })).toBeVisible();

  await page.getByLabel('Your question').press('Enter');

  await expect(page.getByRole('log', {
    name: 'Conversation',
  })).toContainText(validAnswer.answer);

  await expect(page.getByRole('alert').filter({
    hasText: 'The language model is unavailable',
  })).toHaveCount(0);

  expect(requests).toBe(2);
});

test('general study rejects unexpected citations', async ({ page }) => {
  await page.route('**/backend/study/ask', async route => {
    await route.fulfill({
      json: {
        ...validAnswer,
        citations: [{ page_number: 1 }],
      },
    });
  });

  await page.goto('/workspace');

  await page.getByLabel('Your question')
    .fill('Explain regression.');

  await page.getByLabel('Your question').press('Enter');

  await expect(page.getByRole('alert').filter({
    hasText: 'invalid general study response',
  })).toBeVisible();

  await expect(page.getByRole('log', {
    name: 'Conversation',
  })).toHaveCount(0);
});

test('cancelled request permits a new question', async ({ page }) => {
  let requests = 0;
  let releaseFirst!: () => void;

  const firstResponse = new Promise<void>(resolve => {
    releaseFirst = resolve;
  });

  await page.route('**/backend/study/ask', async route => {
    requests += 1;

    if (requests === 1) {
      await firstResponse;

      await route.fulfill({
        json: {
          ...validAnswer,
          answer: 'Cancelled stale answer.',
        },
      }).catch(() => {});

      return;
    }

    await route.fulfill({ json: validAnswer });
  });

  await page.goto('/workspace');

  const question = page.getByLabel('Your question');

  await question.fill('First question.');

  await page.getByLabel('Your question').press('Enter');

  try {
    await expect.poll(() => requests).toBe(1);

    await page.getByRole('button', {
      name: 'Cancel', exact: true,
    }).click();

    await expect(question).toBeEnabled();

    await question.fill('Second question.');

    await page.getByLabel('Your question').press('Enter');

    const answer = page.getByRole('log', {
      name: 'Conversation',
    });

    await expect(answer).toContainText(validAnswer.answer);
    await expect(answer).toContainText('Second question.');

    releaseFirst();

    await expect(answer).not.toContainText(
      'Cancelled stale answer.',
    );
  } finally {
    releaseFirst();
  }
});
