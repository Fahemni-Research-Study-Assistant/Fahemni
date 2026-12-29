import { test, expect } from "./fixtures";
import type { Page } from "@playwright/test";

const PAPER_A = "00000000-0000-4000-8000-000000000101";
const PAPER_B = "00000000-0000-4000-8000-000000000102";
const PASSAGE = "synthetic-passage-1";
const PDF_TEXT = "Supervised learning uses labeled examples.";

function makePdf(): Buffer {
  const stream =
    `BT /F1 18 Tf 50 700 Td (${PDF_TEXT}) Tj ET\n`;

  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] " +
      "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}endstream`,
  ];

  let pdf = "%PDF-1.4\n";
  const offsets = [0];

  objects.forEach((object, index) => {
    offsets.push(Buffer.byteLength(pdf));
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
  });

  const xref = Buffer.byteLength(pdf);

  pdf += `xref\n0 ${offsets.length}\n`;
  pdf += "0000000000 65535 f \n";

  for (const offset of offsets.slice(1)) {
    pdf += `${String(offset).padStart(10, "0")} 00000 n \n`;
  }

  pdf += `trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\n`;
  pdf += `startxref\n${xref}\n%%EOF\n`;

  return Buffer.from(pdf);
}

function citation(paperId = PAPER_A) {
  return {
    paper_id: paperId,
    passage_id: PASSAGE,
    page_number: 1,
    source_id: "synthetic-source",
    section_title: "Introduction",
    start_offset: 0,
    end_offset: PDF_TEXT.length,
  };
}

function answer(question: string, paperId = PAPER_A) {
  return {
    paper_id: paperId,
    question,
    answer: PDF_TEXT,
    citations: [citation(paperId)],
    model_name: "synthetic-test-model",
  };
}

function panel(page: Page) {
  return page.getByRole("region", { name: "Paper Study", exact: true });
}

function result(page: Page) {
  return panel(page).getByRole("article", {
    name: "Paper study response",
  });
}

async function upload(page: Page, name = "paper-a.pdf") {
  await page.getByLabel("Upload a PDF document").setInputFiles({
    name,
    mimeType: "application/pdf",
    buffer: makePdf(),
  });

  await expect(
    panel(page).getByLabel("Study operation"),
  ).toBeVisible();
}

async function setup(page: Page) {
  let uploads = 0;

  await page.route("**/backend/papers", async route => {
    expect(route.request().method()).toBe("POST");
    uploads += 1;

    await route.fulfill({
      json: { paper_id: uploads === 1 ? PAPER_A : PAPER_B },
    });
  });

  await page.route("**/backend/papers/*/notes*", async route => {
    await route.fulfill({ json: [] });
  });

  await page.route("**/backend/papers/*/audio-records*", async route => {
    await route.fulfill({ json: [] });
  });

  await page.route("**/backend/papers/*/concept-graph", async route => {
    await route.fulfill({
      status: 404,
      json: { detail: "No saved graph" },
    });
  });

  await page.goto("/workspace");

  await expect(panel(page)).toContainText(
    "Upload a PDF to study its contents.",
  );

  await upload(page);

  await expect(page.getByText(`Paper ID: ${PAPER_A}`, {
    exact: true,
  })).toBeVisible();
}

test("paper study requires an uploaded paper", async ({ page }) => {
  await page.goto("/workspace");

  await expect(panel(page)).toContainText(
    "Upload a PDF to study its contents.",
  );

  await expect(
    panel(page).getByLabel("Study operation"),
  ).toHaveCount(0);
});

const cases = [
  {
    mode: "ask",
    label: "Ask a question",
    input: "What is supervised learning?",
    payload: { question: "What is supervised learning?" },
    response: answer("What is supervised learning?"),
  },
  {
    mode: "summary",
    label: "Full-paper summary",
    input: "",
    payload: undefined,
    response: {
      paper_id: PAPER_A,
      content: PDF_TEXT,
      citations: [citation()],
      model_name: "synthetic-test-model",
      passage_count: 1,
      batch_count: 1,
    },
  },
  {
    mode: "section-summary",
    label: "Section summary",
    input: "Introduction",
    payload: { section_title: "Introduction" },
    response: {
      paper_id: PAPER_A,
      section_title: "Introduction",
      content: PDF_TEXT,
      citations: [citation()],
      model_name: "synthetic-test-model",
      passage_count: 1,
      batch_count: 1,
    },
  },
  {
    mode: "jargon/explain",
    label: "Explain terminology",
    input: "Supervised learning",
    payload: { term: "Supervised learning" },
    response: {
      paper_id: PAPER_A,
      term: "Supervised learning",
      content: PDF_TEXT,
      citations: [citation()],
    },
  },
  {
    mode: "background",
    label: "Background explanation",
    input: "Supervised learning",
    payload: { term: "Supervised learning" },
    response: {
      paper_id: PAPER_A,
      term: "Supervised learning",
      paper_evidence: {
        label: "paper_evidence",
        content: PDF_TEXT,
        citations: [citation()],
      },
      general_background: {
        label: "general_background",
        content: "Classification is one common application.",
        citations: [],
      },
    },
  },
];

for (const scenario of cases) {
  test(`paper study supports ${scenario.mode}`, async ({ page }) => {
    await setup(page);

    await page.route(
      `**/backend/papers/${PAPER_A}/${scenario.mode}`,
      async route => {
        expect(route.request().method()).toBe("POST");

        if (scenario.payload === undefined) {
          expect(route.request().postData()).toBeNull();
        } else {
          expect(route.request().postDataJSON()).toEqual(
            scenario.payload,
          );
        }

        await route.fulfill({ json: scenario.response });
      },
    );

    const study = panel(page);

    await study.getByLabel("Study operation")
      .selectOption(scenario.mode);

    const submit = study.getByRole("button", {
      name: scenario.label,
      exact: true,
    });

    if (scenario.input) {
      await expect(submit).toBeDisabled();
      await study.getByRole("textbox").fill(scenario.input);
    }

    await expect(submit).toBeEnabled();
    await submit.click();

    await expect(result(page)).toContainText(PDF_TEXT);
    await expect(result(page)).toContainText("Source 1 - Page 1");
    await expect(result(page)).toContainText(PASSAGE);

    if (scenario.mode.includes("summary")) {
      await expect(result(page)).toContainText("Passages processed: 1");
      await expect(result(page)).toContainText("Batches: 1");
    }

    if (scenario.mode === "background") {
      await expect(result(page)).toContainText("Paper evidence");
      await expect(result(page)).toContainText("General background");
      await expect(result(page)).toContainText(
        "Additional knowledge, not evidence from this paper.",
      );
      await expect(result(page)).toContainText(
        "Classification is one common application.",
      );
    }
  });
}

test("failed study request can be retried", async ({ page }) => {
  await setup(page);

  const question = "Explain the method.";
  let requests = 0;

  await page.route(
    `**/backend/papers/${PAPER_A}/ask`,
    async route => {
      requests += 1;

      if (requests === 1) {
        await route.fulfill({
          status: 503,
          json: { detail: "Synthetic model unavailable" },
        });
      } else {
        await route.fulfill({ json: answer(question) });
      }
    },
  );

  const study = panel(page);

  await study.getByRole("textbox").fill(question);
  await study.getByRole("button", {
    name: "Ask a question", exact: true,
  }).click();

  await expect(study.getByRole("alert")).toContainText(
    "Synthetic model unavailable",
  );

  await study.getByRole("button", {
    name: "Retry study request",
  }).click();

  await expect(result(page)).toContainText(PDF_TEXT);
  await expect(study.getByRole("alert")).toHaveCount(0);
  expect(requests).toBe(2);
});

test("cross-paper citations are rejected", async ({ page }) => {
  await setup(page);

  const question = "Explain the method.";

  await page.route(
    `**/backend/papers/${PAPER_A}/ask`,
    async route => {
      await route.fulfill({
        json: {
          ...answer(question),
          citations: [citation(PAPER_B)],
        },
      });
    },
  );

  await panel(page).getByRole("textbox").fill(question);

  await panel(page).getByRole("button", {
    name: "Ask a question", exact: true,
  }).click();

  await expect(panel(page).getByRole("alert")).toContainText(
    "citation from another paper",
  );

  await expect(result(page)).toHaveCount(0);
});

test("cancellation prevents stale study results", async ({ page }) => {
  await setup(page);

  const question = "Explain the method.";

  let release!: () => void;
  let started!: () => void;
  let finished!: () => void;

  const gate = new Promise<void>(resolve => { release = resolve; });
  const entered = new Promise<void>(resolve => { started = resolve; });
  const completed = new Promise<void>(resolve => { finished = resolve; });

  await page.route(
    `**/backend/papers/${PAPER_A}/ask`,
    async route => {
      started();
      await gate;

      try {
        await route.fulfill({ json: answer(question) });
      } catch {
        // Browser cancellation may close the intercepted request.
      } finally {
        finished();
      }
    },
  );

  const study = panel(page);

  await study.getByRole("textbox").fill(question);

  await study.getByRole("button", {
    name: "Ask a question", exact: true,
  }).click();

  try {
    await entered;

    await study.getByRole("button", {
      name: "Cancel study request",
    }).click();

    await expect(study.getByRole("status")).toContainText(
      "Request cancelled.",
    );
  } finally {
    release();
  }

  await completed;

  await expect(result(page)).toHaveCount(0);

  await expect(study.getByRole("button", {
    name: "Ask a question", exact: true,
  })).toBeEnabled();
});

test("replacing a paper clears the previous study response", async ({ page }) => {
  await setup(page);

  const question = "Explain the method.";

  await page.route(
    `**/backend/papers/${PAPER_A}/ask`,
    route => route.fulfill({ json: answer(question) }),
  );

  await panel(page).getByRole("textbox").fill(question);

  await panel(page).getByRole("button", {
    name: "Ask a question", exact: true,
  }).click();

  await expect(result(page)).toContainText(PDF_TEXT);

  await upload(page, "paper-b.pdf");

  await expect(page.getByText(`Paper ID: ${PAPER_B}`, {
    exact: true,
  })).toBeVisible();

  await expect(result(page)).toHaveCount(0);
  await expect(panel(page).getByRole("textbox")).toHaveValue("");
});

test("PDF text selection transfers text and page context", async ({ page }) => {
  await setup(page);

  const span = page.locator(".react-pdf__Page__textContent span")
    .filter({ hasText: PDF_TEXT }).first();

  await expect(span).toBeVisible();

  await span.evaluate(element => {
    const range = document.createRange();
    range.selectNodeContents(element);

    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);

    element.dispatchEvent(new MouseEvent("mouseup", {
      bubbles: true,
    }));
  });

  await page.getByRole("button", {
    name: "Ask about selection", exact: true,
  }).click();

  await expect(panel(page)).toContainText(
    "Selected text from PDF page 1.",
  );

  await expect(panel(page).getByRole("textbox")).toHaveValue(
    `Explain the following selected text from page 1:\n${PDF_TEXT}`,
  );

  await expect(panel(page).getByLabel("Study operation"))
    .toHaveValue("ask");
});

test("inspect and save cited jargon, then reopen saved records", async ({ page }) => {
  await setup(page);
  const storedId = "00000000-0000-4000-8000-000000000201";
  const term = "Supervised learning";
  const cited = { ...citation(), passage_id: `${storedId}-c1` };
  const saved = { jargon_id: "saved-jargon", paper_id: PAPER_A, term,
    definition: PDF_TEXT, explanation_origin: "paper", passage_id: storedId,
    page_number: 1, quote: PDF_TEXT };
  let writes = 0;
  await page.route(`**/backend/papers/${PAPER_A}`, route => route.fulfill({json: {
    paper_id: PAPER_A, passages: [{ ...cited, passage_id: storedId,
      text: PDF_TEXT, start_offset: null, end_offset: null }],
  }}));
  await page.route(`**/backend/papers/${PAPER_A}/jargon/explain`, route => route.fulfill({json: {
    paper_id: PAPER_A, term, content: PDF_TEXT, citations: [cited],
  }}));
  await page.route(`**/backend/papers/${PAPER_A}/jargon`, async route => {
    expect(route.request().postDataJSON()).toEqual({term, definition: PDF_TEXT,
      explanation_origin: "paper", passage_id: storedId, page_number: 1, quote: PDF_TEXT});
    writes++;
    await route.fulfill({status: 201, json: saved});
  });
  await page.route("**/backend/papers/*/jargon?*", route => route.fulfill({json:
    route.request().url().includes(PAPER_A) && writes ? [saved] : [],
  }));
  const study = panel(page);
  await study.getByLabel("Study operation").selectOption("jargon/explain");
  await study.getByRole("textbox").fill(term);
  await study.getByRole("button", {name: "Explain terminology", exact: true}).click();
  await study.getByRole("button", {name: "Inspect source 1", exact: true}).click();
  await expect(study.getByRole("status").filter({hasText: PDF_TEXT})).toBeVisible();
  await study.getByRole("button", {name: "Save jargon using source 1", exact: true}).click();
  await expect(study.getByText("Jargon saved to database.", {exact: true})).toBeVisible();
  const jargon = page.getByRole("region", {name: "Saved jargon"});
  await expect(jargon.getByRole("heading", {name: term})).toBeVisible();
  await jargon.getByRole("button", {name: "Open page 1"}).click();
  await upload(page, "paper-b.pdf");
  await expect(page.getByText(`Paper ID: ${PAPER_B}`, {exact: true})).toBeVisible();
  await expect(jargon.getByText("No saved jargon yet.")).toBeVisible();
  await page.route("**/backend/papers", route => route.fulfill({json: {paper_id: PAPER_A}}));
  await page.reload();
  await upload(page);
  await expect(jargon.getByRole("heading", {name: term})).toBeVisible();
  expect(writes).toBe(1);
});
