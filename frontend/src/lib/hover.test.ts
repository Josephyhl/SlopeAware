import { describe, expect, it, vi } from "vitest";
import { createHover } from "./hover";

describe("hover store", () => {
  it("tells listeners about changes only, until they leave", () => {
    const hover = createHover();
    const seen = vi.fn(() => hover.get());
    const leave = hover.subscribe(seen);
    hover.set(120);
    hover.set(120);
    hover.set(null);
    expect(seen.mock.results.map((r) => r.value)).toEqual([120, null]);
    leave();
    hover.set(5);
    expect(seen).toHaveBeenCalledTimes(2);
    expect(hover.get()).toBe(5);
  });

  it("lets a listener leave while others are told", () => {
    const hover = createHover();
    const last = vi.fn();
    const leave = hover.subscribe(() => leave());
    hover.subscribe(last);
    hover.set(1);
    hover.set(2);
    expect(last).toHaveBeenCalledTimes(2);
  });
});
