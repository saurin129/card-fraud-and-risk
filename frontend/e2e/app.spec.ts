import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { expect, type Page, test } from "@playwright/test";

const PASSWORD = "a-long-made-up-password";
const DEMO_PASSWORD = process.env.LOCAL_DEMO_PASSWORD ?? "local-demo-password";
// On a development computer the emailed codes are written to the API log.
const LOGS = process.env.API_LOGS ?? "docker compose logs --no-log-prefix api";

const press = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true }).click();

async function signIn(page: Page, username: string, password: string) {
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await press(page, "Sign in");
}

function lastCode(username: string): string {
  const log = execSync(LOGS, { cwd: "..", encoding: "utf8", maxBuffer: 1e8 });
  const codes = [...log.matchAll(/the code for (\S+) is (\d{6})/g)];
  return codes.findLast((found) => found[1] === username)![2];
}

/** 60 ordinary days in Chicago, then a large swipe in Miami 40 minutes after a purchase at home. */
function history(): string {
  const day = (ago: number) => new Date(Date.now() - ago * 86_400_000).toISOString().slice(0, 10);
  const rows = [
    "transaction_time,merchant_name,merchant_category,purchase_amount,tip_amount,service_charge,currency,country,city,entry_method,status",
  ];
  for (let ago = 61; ago >= 2; ago--) {
    rows.push(
      `${day(ago)}T12:00:00-06:00,Corner Pantry,grocery,${20 + (ago % 9)}.50,,no,USD,US,Chicago,chip,posted`,
    );
  }
  rows.push(
    `${day(2)}T13:40:00-05:00,Bayside Electronics,electronics,2400.00,,no,USD,US,Miami,swipe,pending`,
    `${day(3)}T12:00:00-06:00,Broken Row,grocery,a lot,,no,USD,US,Chicago,chip,posted`,
  );
  return rows.join("\n");
}

test("a new cardholder and the analyst, from sign-up to a decision", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(String(error)));
  const wide = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const name = `t${Date.now().toString(36)}`;

  await test.step("create an account", async () => {
    await page.goto("/");
    await press(page, "Create an account");
    await page.getByLabel("Username").fill("maya.r");
    await expect(page.getByText("That username is taken.")).toBeVisible();
    await page.getByLabel("Username").fill(name);
    await expect(page.getByText(`${name} is available.`)).toBeVisible();
    await page.getByLabel("Email").fill(`${name}@example.com`);
    await page.getByLabel("Password").fill(PASSWORD);
    await press(page, "Create account");
    await page.getByLabel("6-digit code").waitFor();
    await press(page, "Send a new code");
    await expect(page.getByText("A new code is on its way.")).toBeVisible();
    await page.getByLabel("6-digit code").fill(lastCode(name));
    await press(page, "Confirm");
    await expect(page.getByText("Account ready.")).toBeVisible();
    await signIn(page, name, "not-the-password");
    await expect(page.getByText("Username or password is incorrect.")).toBeVisible();
    await signIn(page, name, PASSWORD);
    await page.getByRole("heading", { name: "Where do you live?" }).waitFor();
    await page.getByLabel("City").selectOption("Chicago");
    await press(page, "Save and continue");
    await expect(page.getByText("You have no past purchases yet")).toBeVisible();
  });

  await test.step("upload a file", async () => {
    await page.getByRole("link", { name: "My transactions" }).click();
    const file = { name: "history.csv", mimeType: "text/csv", buffer: Buffer.from(history()) };
    await page.getByLabel("Choose a CSV file").setInputFiles(file);
    await expect(page.getByText("60 posted rows, 1 pending row and 1 row with a problem.")).toBeVisible();
    await expect(page.getByText("Line 63, purchase amount")).toBeVisible();
    await press(page, "Add 61 rows");
    await expect(page.getByText("Added 61 rows.")).toBeVisible();
    await expect(page.getByText("1 to 25 of 61")).toBeVisible();
    await press(page, "Bayside Electronics");
    // In the list of reasons, because the detailed review repeats the sentence when it is done.
    const reasons = page.getByRole("listitem");
    await expect(reasons.filter({ hasText: "Chicago 40 minutes earlier" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Bank view" })).toBeVisible();
    expect(await wide()).toBeLessThanOrEqual(0);
  });

  await test.step("download a file", async () => {
    await page.getByLabel("Flagged only").check();
    await expect(page.getByText("1 to 1 of 1")).toBeVisible();
    const started = page.waitForEvent("download");
    await page.getByRole("link", { name: "Download these as CSV" }).click();
    const text = readFileSync(await (await started).path(), "utf8");
    expect(text.trim().split("\n")).toHaveLength(2);
    expect(text).toContain("Bayside Electronics");
    expect(text).not.toContain("risk"); // the bank's score stays out, even in the demo
  });

  await test.step("a flagged charge gets a detailed review", async () => {
    await page.getByRole("link", { name: "Check a charge" }).click();
    await page.getByLabel("Merchant").fill("Harbor Electronics");
    await page.getByLabel("Category").selectOption("electronics");
    await page.getByLabel("How the card was used").selectOption("keyed");
    await page.getByLabel("Purchase").fill("2400");
    await page.getByLabel("Country").selectOption("MX");
    await page.getByLabel("City").selectOption("Mexico City");
    await press(page, "Check this charge");
    await page.getByRole("heading", { name: "Harbor Electronics, $2,400.00" }).waitFor();
    // The local stand-in writes this sentence after the first result is already on the page.
    await expect(page.getByText("If you did not make this charge, contact your bank.")).toBeVisible();
    await press(page, "Check another charge");
  });

  await test.step("check a charge with a mistaken tip", async () => {
    await page.getByLabel("Merchant").fill("Noodle House");
    await page.getByLabel("Category").selectOption("restaurant");
    await page.getByLabel("Purchase").fill("45");
    await page.getByLabel("Add a tip").check();
    await page.getByLabel("Tip in percent").fill("200");
    await expect(page.getByText("This tip looks like a mistake")).toBeVisible();
    await press(page, "Change the tip to $8.55");
    await expect(page.getByText("This tip looks like a mistake")).toBeHidden();
    await expect(page.getByText("$53.55")).toBeVisible();
    await press(page, "Check this charge");
    await expect(page.getByRole("heading", { name: "Noodle House, $53.55" })).toBeFocused();
    await expect(page.getByText("Reviewing details")).toBeHidden();
    expect(await wide()).toBeLessThanOrEqual(0);
  });

  await test.step("an ended session keeps the form", async () => {
    await page.getByLabel("Merchant").fill("Second Bell Coffee");
    await page.context().clearCookies();
    await press(page, "Check this charge");
    const box = page.getByRole("dialog");
    await box.getByLabel("Password").fill(PASSWORD);
    await box.getByRole("button", { name: "Sign in" }).click();
    await expect(box).toBeHidden();
    await press(page, "Check this charge");
    await page.getByRole("heading", { name: "Second Bell Coffee, $53.55" }).waitFor();
    await press(page, "Sign out");
  });

  await test.step("the analyst clears the flag", async () => {
    await signIn(page, "analyst.demo", DEMO_PASSWORD);
    await page.getByLabel("Cardholder username").fill(name);
    await expect(page.getByText("1 to 2 of 2")).toBeVisible();
    expect(await wide()).toBeLessThanOrEqual(0);
    await page.getByRole("link", { name: "Harbor Electronics" }).click();
    await expect(page.getByText("This is a scripted stand-in, not AI.")).toBeVisible();
    await page.getByText("Places and trips").click();
    expect(await wide()).toBeLessThanOrEqual(0);
    await page.getByRole("link", { name: "Back to the queue" }).click();
    await page.getByLabel("Cardholder username").fill(name);
    await page.getByRole("link", { name: "Bayside Electronics" }).click();
    await expect(page.getByRole("button", { name: "Clear this charge" })).toBeDisabled();
    await page.getByLabel("Note").fill("Called the cardholder. They were on a trip.");
    expect(await wide()).toBeLessThanOrEqual(0);
    await press(page, "Clear this charge");
    await expect(page.getByRole("heading", { name: "Change the decision" })).toBeVisible();
    await expect(page.getByText("They were on a trip.")).toBeVisible();
    await press(page, "Sign out");
  });

  await test.step("reset the password, then see the decision but not the note", async () => {
    await press(page, "Forgot your password?");
    await page.getByLabel("Username").fill(name);
    await press(page, "Send code");
    await page.getByLabel("6-digit code").waitFor();
    await page.getByLabel("6-digit code").fill(lastCode(name));
    await page.getByLabel("New password").fill(`${PASSWORD}-2`);
    await press(page, "Change password");
    await expect(page.getByText("Password changed.")).toBeVisible();
    await signIn(page, name, `${PASSWORD}-2`);
    await page.getByRole("link", { name: "My transactions" }).click();
    await page.getByLabel("Search merchants").fill("Bayside");
    await press(page, "Bayside Electronics");
    await expect(page.getByText("Cleared", { exact: true })).toBeVisible();
    await expect(page.getByText("on a trip")).toHaveCount(0);
  });

  expect(problems).toEqual([]);
});
