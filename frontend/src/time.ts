/** Minutes that a time zone is ahead of UTC at a moment. */
function offsetAt(moment: number, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
  }).formatToParts(moment);
  const get = (type: string) => Number(parts.find((p) => p.type === type)!.value);
  const wall = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"));
  return Math.round((wall - Math.floor(moment / 60_000) * 60_000) / 60_000);
}

function withOffset(wall: string, minutes: number): string {
  const size = Math.abs(minutes);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${wall}:00${minutes < 0 ? "-" : "+"}${two(Math.floor(size / 60))}:${two(size % 60)}`;
}

/** The clock time in a city now, as a datetime-local field wants it: 2026-12-05T18:42 */
export function wallTimeNow(timeZone: string, now = Date.now()): string {
  return new Date(now + offsetAt(now, timeZone) * 60_000).toISOString().slice(0, 16);
}

/** Add the city's own offset to a clock time: 2026-12-05T18:42:00-06:00 */
export function zonedTime(wall: string, timeZone: string): string {
  const asUtc = Date.parse(`${wall}Z`);
  // The offset depends on the moment and the moment on the offset, so refine once.
  const guess = offsetAt(asUtc, timeZone);
  return withOffset(wall, offsetAt(asUtc - guess * 60_000, timeZone));
}

/** Show a charge at the clock time where it happened, not the reader's. */
export function showLocal(iso: string): string {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  }).format(Date.parse(`${iso.slice(0, 16)}Z`));
}

export function showMoment(iso: string): string {
  return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short" }).format(
    Date.parse(iso),
  );
}
