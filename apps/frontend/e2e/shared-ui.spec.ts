import { expect, test } from "./fixtures";

test("workspace renders themed shared study controls", async ({ page }) => {
  await page.goto("/workspace");

  const question = page.getByLabel("General study question");
  const ask = page.getByRole("button", {
    name: "Ask general question",
  });

  await expect(question).toHaveAttribute("data-slot", "textarea");
  await expect(ask).toHaveAttribute("data-slot", "button");
  await expect(ask).toBeDisabled();

  await question.fill("What is machine learning?");
  await expect(ask).toBeEnabled();

  await expect(ask).toHaveCSS(
    "background-color",
    "rgb(217, 210, 235)",
  );

  await question.clear();
  await expect(ask).toBeDisabled();

  await page.getByText("Import research papers", {
    exact: true,
  }).click();

  const identifier = page.getByLabel("DOI", { exact: true });
  const lookup = page.getByRole("button", {
    name: "Look up paper",
  });

  await expect(identifier).toHaveAttribute("data-slot", "input");
  await expect(lookup).toHaveAttribute("data-slot", "button");
  await expect(lookup).toBeDisabled();

  await identifier.fill("10.21105/joss.03021");
  await expect(lookup).toBeEnabled();

  await identifier.clear();
  await expect(lookup).toBeDisabled();
});
