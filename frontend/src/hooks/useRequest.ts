import { useEffect, useState } from "react";

export type RequestState<T> = { status: "idle" } | { status: "loading" } | { status: "ready"; data: T } | { status: "error"; message: string };

/** Runs `start` whenever it changes and drops answers that arrive late; idle while `start` is null. Memoize `start`. */
export function useRequest<T>(start: (() => Promise<T>) | null): RequestState<T> {
  const [state, setState] = useState<RequestState<T>>({ status: "idle" });
  useEffect(() => {
    if (!start) {
      setState({ status: "idle" });
      return;
    }
    let cancelled = false;
    setState({ status: "loading" });
    start()
      .then((data) => !cancelled && setState({ status: "ready", data }))
      .catch((e: Error) => !cancelled && setState({ status: "error", message: e.message }));
    return () => {
      cancelled = true;
    };
  }, [start]);
  return state;
}
