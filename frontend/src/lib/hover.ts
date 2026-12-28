import { useState } from "react";

/**
 * The distance pointed at along the route, kept outside React state: it changes with every mouse
 * move, and only the two markers that follow it need to know.
 */
export interface Hover {
  get: () => number | null;
  set: (distanceM: number | null) => void;
  subscribe: (listener: () => void) => () => void;
}

export function createHover(): Hover {
  let distance: number | null = null;
  const listeners = new Set<() => void>();
  return {
    get: () => distance,
    set(d) {
      if (d === distance) return;
      distance = d;
      for (const listener of [...listeners]) listener();
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}

export const useHoverStore = () => useState(createHover)[0];
