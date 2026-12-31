export const STOWE_TZ = "America/New_York";

function offsetMs(utcMs: number, timeZone: string): number {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })
      .formatToParts(new Date(utcMs))
      .map((p) => [p.type, p.value]),
  );
  const asUtc = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second);
  return asUtc - Math.floor(utcMs / 1000) * 1000;
}

/** "YYYY-MM-DDTHH:mm" wall-clock time in `timeZone` to UTC milliseconds. */
export function zonedToUtc(local: string, timeZone = STOWE_TZ): number {
  const [d, t = "00:00"] = local.split("T");
  const [y, m, day] = d.split("-").map(Number);
  const [h, min] = t.split(":").map(Number);
  const wall = Date.UTC(y, m - 1, day, h, min);
  let utc = wall - offsetMs(wall, timeZone);
  utc = wall - offsetMs(utc, timeZone);
  return utc;
}

/** UTC instant to the "YYYY-MM-DDTHH:mm" value of a datetime-local input in `timeZone`. */
export function utcToZonedInput(utcMs: number, timeZone = STOWE_TZ): string {
  const shifted = new Date(utcMs + offsetMs(utcMs, timeZone));
  return shifted.toISOString().slice(0, 16);
}

export function formatLocal(utcMs: number, timeZone = STOWE_TZ, withZone = true): string {
  return new Intl.DateTimeFormat("en-US", { timeZone, month: "short", day: "numeric", hour: "numeric", minute: "2-digit", ...(withZone ? { timeZoneName: "short" } : {}) }).format(new Date(utcMs));
}

/** "9:10 PM" */
export const clock = (iso: string, timeZone = STOWE_TZ) => new Date(iso).toLocaleTimeString("en-US", { timeZone, hour: "numeric", minute: "2-digit" });
