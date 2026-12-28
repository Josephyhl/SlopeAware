// Requests to the FastAPI backend. Failures surface as errors; nothing falls back to demo data.

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
  }
}

const unreachable = () => new ApiError("The SlopeAware backend is not reachable. Start it with uvicorn and retry.", 0, "unreachable");

export async function call<T>(base: string, path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw unreachable();
  }
  const body = await response.json().catch(() => null);
  // The dev proxy answers 502-504 without a JSON body when uvicorn is not running.
  if (!response.ok && !body?.error && response.status >= 502 && response.status <= 504) throw unreachable();
  if (!response.ok) {
    const error = body?.error;
    const detail = Array.isArray(error?.details) ? `: ${error.details.map((d: { msg: string }) => d.msg).join("; ")}` : "";
    throw new ApiError(`${error?.message ?? `Request failed with HTTP ${response.status}`}${detail}`, response.status, error?.code ?? "http");
  }
  return body as T;
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const cancelled = () => reject(new DOMException("Cancelled", "AbortError"));
    if (signal?.aborted) return cancelled();
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      cancelled();
    }, { once: true });
  });

const FIRST_WAIT_MS = 100;

/**
 * Time to the next status read: a fixed share of the time already spent, at most `maxMs`. A job that
 * takes half a second is seen soon after it ends, and a long one is not asked about more often.
 */
export const nextWait = (elapsedMs: number, maxMs: number) => Math.min(maxMs, Math.max(FIRST_WAIT_MS, elapsedMs * 0.2));

interface Job {
  id: string;
  status: string;
}

/** Reads a backend job until it is no longer pending; aborting the signal also cancels the job. */
export async function follow<T extends Job>(
  base: string,
  first: T,
  o: { statusPath: string; cancelPath: string; maxWaitMs: number; pending: (job: T) => boolean; onProgress: (job: T) => void; signal?: AbortSignal },
): Promise<T> {
  const cancel = () => void call(base, o.cancelPath, { method: "DELETE" }).catch(() => undefined);
  o.signal?.addEventListener("abort", cancel);
  const started = Date.now();
  let job = first;
  while (o.pending(job)) {
    o.onProgress(job);
    if (job.status !== "completed") await sleep(nextWait(Date.now() - started, o.maxWaitMs), o.signal);
    job = await call<T>(base, o.statusPath, { signal: o.signal });
  }
  o.signal?.removeEventListener("abort", cancel);
  return job;
}
