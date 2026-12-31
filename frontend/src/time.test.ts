import { expect, test } from "vitest";
import { showLocal, wallTimeNow, zonedTime } from "./time";

test("the clock time in a city follows daylight saving", () => {
  expect(wallTimeNow("America/Chicago", Date.UTC(2026, 11, 5, 18, 42))).toBe("2026-12-05T12:42");
  expect(wallTimeNow("America/Chicago", Date.UTC(2026, 6, 5, 18, 42))).toBe("2026-07-05T13:42");
});

test("a clock time gets the offset of its own city and date", () => {
  expect(zonedTime("2026-12-05T18:42", "America/Chicago")).toBe("2026-12-05T18:42:00-06:00");
  expect(zonedTime("2026-07-05T18:42", "America/Chicago")).toBe("2026-07-05T18:42:00-05:00");
  expect(zonedTime("2026-12-05T18:42", "Asia/Kolkata")).toBe("2026-12-05T18:42:00+05:30");
  // One hour after the clocks went forward on 2026-03-08.
  expect(zonedTime("2026-03-08T03:30", "America/Chicago")).toBe("2026-03-08T03:30:00-05:00");
});

test("a charge is shown at the time where it happened", () => {
  expect(showLocal("2026-12-05T18:42:00+09:00").replace(/\s/g, " ")).toBe("Dec 5, 2026, 6:42 PM");
});
