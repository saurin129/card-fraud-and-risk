import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

type Answer = [status: number, body?: unknown] | "no answer";
type Call = { path: string; headers: Record<string, string>; body: any };

const HOME = { country: "US", city: "Austin", currency: "USD", time_zone: "America/Chicago" };
const PRIYA = { username: "priya.s", role: "cardholder", display_name: "Priya", home: HOME };
const REFERENCE = {
  categories: ["restaurant"],
  entry_methods: ["chip", "online"],
  currencies: [
    { code: "USD", decimal_places: 2 },
    { code: "JPY", decimal_places: 0 },
  ],
  cities: [HOME],
};
const TIP = { outcome: "no_tip", percent: 0, usual_percent: 19, usual_from_history: false };
const CHARGE = {
  id: 1,
  transaction_time: "2026-12-05T18:42:00-06:00",
  merchant_name: "Barton Diner",
  merchant_category: "restaurant",
  purchase_amount: "45.00",
  tip_amount: "0.00",
  total_amount: "45.00",
  service_charge_included: false,
  currency: "USD",
  country: "US",
  city: "Austin",
  entry_method: "chip",
  status: "posted",
  assessment: { id: 1, fraud_score: 5, band: "low", confidence: "high", tip: TIP, reasons: [], agent_status: "not_run", explanation: null },
  flag: null,
};

let answers: Record<string, Answer>;
let calls: Call[];
const sent = (path: string) => calls.filter((call) => call.path === path);

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  calls = [];
  answers = {
    "/api/me": [200, PRIYA],
    "/api/reference": [200, REFERENCE],
    "/api/transactions": [200, { total: 5, items: [] }],
    "/api/charges": [201, CHARGE],
  };
  vi.stubGlobal("fetch", async (url: string, options: RequestInit) => {
    const path = url.split("?")[0];
    calls.push({
      path,
      headers: options.headers as Record<string, string>,
      body: options.body && JSON.parse(options.body as string),
    });
    const answer = answers[path] ?? [404, { detail: "Not found." }];
    if (answer === "no answer") throw new TypeError("network error");
    return new Response(JSON.stringify(answer[1] ?? {}), { status: answer[0] });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const type = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

async function fillCharge() {
  render(<App />);
  await screen.findByLabelText("Merchant");
  type("Merchant", "Barton Diner");
  type("Category", "restaurant");
  type("Purchase", "45");
}

test.each<[string, Answer]>([
  ["cannot be reached", "no answer"],
  ["reports an outage", [503]],
  ["has been removed for the night", [404, { message: "Not Found" }]],
])("says the demo is asleep when the API %s, then recovers", async (_, answer) => {
  answers["/api/me"] = answer;
  render(<App />);
  await screen.findByRole("heading", { name: "The demo is asleep" });
  answers["/api/me"] = [200, PRIYA];
  press("Check now");
  expect(await screen.findByRole("heading", { name: "Check a charge" })).toBeTruthy();
});

test("shows the sign-in page to someone who is signed out", async () => {
  answers["/api/me"] = [401];
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(screen.queryByText("Please sign in again")).toBeNull();
});

test("a percent tip is sent as an amount, with the time in the city's zone", async () => {
  await fillCharge();
  fireEvent.click(screen.getByLabelText("Add a tip"));
  type("Tip in percent", "18");
  type("Date and time", "2026-12-05T18:42");
  expect(screen.getByText("$53.10")).toBeTruthy();
  press("Check this charge");
  await screen.findByRole("heading", { name: "Barton Diner, $45.00" });
  expect(sent("/api/charges")[0].body).toMatchObject({
    purchase_amount: "45",
    tip_amount: "8.10",
    transaction_time: "2026-12-05T18:42:00-06:00",
  });
});

test("trying again sends the same key, and a changed form sends a new one", async () => {
  await fillCharge();
  const key = (n: number) => sent("/api/charges")[n].headers["Idempotency-Key"];
  answers["/api/charges"] = [503];
  press("Check this charge");
  await screen.findByRole("alert");
  press("Check this charge");
  await waitFor(() => expect(sent("/api/charges").length).toBe(2));
  expect(key(1)).toBe(key(0));
  await screen.findByRole("alert");
  type("Purchase", "46");
  press("Check this charge");
  await waitFor(() => expect(sent("/api/charges").length).toBe(3));
  expect(key(2)).not.toBe(key(0));
});

test("shows the server's message beside the field it is about", async () => {
  answers["/api/charges"] = [
    422,
    { detail: { field: "purchase_amount", message: "Use at most 2 decimals." } },
  ];
  await fillCharge();
  press("Check this charge");
  await screen.findByText("Use at most 2 decimals.");
  expect(screen.getByLabelText("Purchase").getAttribute("aria-invalid")).toBe("true");
});

test("leaves the bank view out when the server does not send it", async () => {
  await fillCharge();
  press("Check this charge");
  await screen.findByText("This looks like your normal spending.");
  expect(screen.queryByText("Bank view")).toBeNull();
});

test("an ended session asks for the password and keeps the form", async () => {
  await fillCharge();
  answers["/api/charges"] = [401];
  press("Check this charge");
  await screen.findByText("Please sign in again");
  answers["/api/auth/login"] = [200, PRIYA];
  type("Password", "local-demo-password");
  fireEvent.submit(screen.getByLabelText("Password"));
  await waitFor(() => expect(screen.queryByText("Please sign in again")).toBeNull());
  expect((screen.getByLabelText("Merchant") as HTMLInputElement).value).toBe("Barton Diner");
});

test("a list that failed when the session ended loads after signing in again", async () => {
  await fillCharge();
  answers["/api/transactions"] = [401];
  fireEvent.click(screen.getByRole("link", { name: "My transactions" }));
  await screen.findByText("Please sign in again");
  answers["/api/transactions"] = [200, { total: 1, items: [CHARGE] }];
  answers["/api/auth/login"] = [200, PRIYA];
  type("Password", "local-demo-password");
  fireEvent.submit(screen.getByLabelText("Password"));
  expect(await screen.findByRole("button", { name: "Barton Diner" })).toBeTruthy();
});

test("shows the rules' result at once, then the detailed review", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const waiting = { ...CHARGE.assessment, agent_status: "queued" };
    answers["/api/charges"] = [201, { ...CHARGE, assessment: waiting }];
    answers["/api/assessments/1"] = [200, { ...CHARGE, assessment: waiting }];
    await fillCharge();
    press("Check this charge");
    await screen.findByText(/Reviewing details/);
    expect(screen.getByText("This looks like your normal spending.")).toBeTruthy();
    const done = { ...waiting, agent_status: "done", fraud_score: 12, explanation: "All fine." };
    answers["/api/assessments/1"] = [200, { ...CHARGE, assessment: done }];
    await vi.advanceTimersByTimeAsync(2_000);
    await screen.findByText("All fine.");
    expect(screen.getByText(/changed the score from 5 to 12/)).toBeTruthy();
    const asked = sent("/api/assessments/1").length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(sent("/api/assessments/1").length).toBe(asked);
  } finally {
    vi.useRealTimers();
  }
});

test("stops waiting for the detailed review after a minute", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const waiting = { ...CHARGE, assessment: { ...CHARGE.assessment, agent_status: "queued" } };
    answers["/api/charges"] = [201, waiting];
    answers["/api/assessments/1"] = [200, waiting];
    await fillCharge();
    press("Check this charge");
    await screen.findByText(/Reviewing details/);
    await vi.advanceTimersByTimeAsync(61_000);
    await screen.findByText(/Detailed review unavailable/);
    const asked = sent("/api/assessments/1").length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(sent("/api/assessments/1").length).toBe(asked);
  } finally {
    vi.useRealTimers();
  }
});
