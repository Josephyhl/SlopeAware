import { useEffect, useState } from "react";

export type RequestState<T> = { status: "idle" } | { status: "loading" } | { status: "ready"; data: T } | { status: "error"; message: string };

/** Runs `start` whenever it changes, aborts the request it replaces and drops late answers; idle while `start` is null. Memoize `start`. */
export function useRequest<T>(start: ((signal: AbortSignal) => Promise<T>) | null): RequestState<T> {
  const [state, setState] = useState<RequestState<T>>({ status: "idle" });
  useEffect(() => {
    if (!start) {
      setState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    setState({ status: "loading" });
    start(signal)
      .then((data) => !signal.aborted && setState({ status: "ready", data }))
      .catch((e: Error) => !signal.aborted && setState({ status: "error", message: e.message }));
    return () => controller.abort();
  }, [start]);
  return state;
}
