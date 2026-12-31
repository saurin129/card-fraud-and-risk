import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("says the demo is running when the API is ready", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200 })));
  render(<App />);
  expect(await screen.findByText(/demo is running/)).toBeTruthy();
});

test("says the demo is asleep when the API reports an outage", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 503 })));
  render(<App />);
  expect(await screen.findByText(/demo is asleep/)).toBeTruthy();
});

test("says the demo is asleep when the API cannot be reached", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network error")));
  render(<App />);
  expect(await screen.findByText(/demo is asleep/)).toBeTruthy();
});
