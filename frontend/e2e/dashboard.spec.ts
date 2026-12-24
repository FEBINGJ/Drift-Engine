import { expect, test } from "@playwright/test";
import { apiGet, apiToken, signIn, tileNumber } from "./helpers";

interface Summary { in_icu: number; deterioration_high: number; readmission_flagged: number; open_alerts: number; replay_step: number }

test("the dashboard numbers are the numbers the API reports", async ({ page, request }) => {
  const token = await apiToken(request, "clinician");
  await signIn(page, "clinician");
  const api = await apiGet<Summary>(request, token, "/dashboard/summary");
  await expect.poll(() => tileNumber(page, "In ICU now")).toBe(api.in_icu);
  expect(await tileNumber(page, "High deterioration risk")).toBe(api.deterioration_high);
  expect(await tileNumber(page, "Readmission above cut-off")).toBe(api.readmission_flagged);
  expect(await tileNumber(page, "Open alerts")).toBe(api.open_alerts);
  await expect(page.getByTestId("replay-step")).toHaveText(String(api.replay_step));
});

test("a tile leads to the matching filtered list, and the list agrees with the tile", async ({ page }) => {
  await signIn(page, "clinician");
  await expect(page.getByTestId("tile-High deterioration risk")).not.toHaveText("–");   // wait until the number has loaded
  const high = await tileNumber(page, "High deterioration risk");
  await page.getByTestId("tile-High deterioration risk").click();
  await expect(page).toHaveURL(/status=in_icu/);
  await expect(page).toHaveURL(/band=High/);
  await expect(page.getByTestId("stay-total")).toHaveText(new RegExp(`^${high} stay`));
});

test("the highest-risk patient on the dashboard opens that patient's page", async ({ page }) => {
  await signIn(page, "clinician");
  await page.getByTestId("stay-row").first().click();
  await expect(page.getByTestId("patient-header")).toBeVisible();
  await expect(page).toHaveURL(/\/stays\/\d+/);
});
