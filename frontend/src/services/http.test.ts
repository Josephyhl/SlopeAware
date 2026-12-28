import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { follow, nextWait } from "./http";

const job = (status: string) => ({ id: "j", status });

describe("following a job", () => {
  let asked: number[];
  let finishAfter: number;

  beforeEach(() => {
    vi.useFakeTimers({ now: 0 });
    asked = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        if (init?.method !== "DELETE") asked.push(Date.now());
        return new Response(JSON.stringify(job(Date.now() >= finishAfter ? "completed" : "running")));
      }),
    );
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  const start = (signal?: AbortSignal) =>
    follow("", job("queued"), {
      statusPath: "/status",
      cancelPath: "/job",
      maxWaitMs: 800,
      pending: (j) => j.status !== "completed",
      onProgress: () => undefined,
      signal,
    });

  it("sees a short job soon after it ends", async () => {
    finishAfter = 500;
    const done = start();
    await vi.runAllTimersAsync();
    expect((await done).status).toBe("completed");
    expect(asked[asked.length - 1] - finishAfter).toBeLessThan(120);
  });

  it("does not ask about a long job more often than every 800 ms", async () => {
    finishAfter = 60_000;
    const done = start();
    await vi.runAllTimersAsync();
    await done;
    const waits = asked.slice(1).map((t, i) => t - asked[i]);
    expect(Math.max(...waits)).toBe(800);
    expect(waits.slice(-60).every((w) => w === 800)).toBe(true);
    expect(asked.length).toBeLessThan(60_000 / 800 + 20);
  });

  it("stops asking and cancels the job when aborted", async () => {
    finishAfter = Infinity;
    const controller = new AbortController();
    const done = start(controller.signal).catch((e: Error) => e.name);
    await vi.advanceTimersByTimeAsync(1000);
    controller.abort();
    expect(await done).toBe("AbortError");
    const before = asked.length;
    await vi.advanceTimersByTimeAsync(5000);
    expect(asked.length).toBe(before);
    expect(fetch).toHaveBeenCalledWith("/job", expect.objectContaining({ method: "DELETE" }));
  });

  it("waits a fifth of the time spent, within limits", () => {
    expect([0, 1000, 10_000].map((t) => nextWait(t, 800))).toEqual([100, 200, 800]);
  });
});
