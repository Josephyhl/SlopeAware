import { Loader2, MapPin, Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { LonLat, Place } from "../types";

interface Props {
  label: string;
  icon: "start" | "end";
  /** Places offered without searching (the demo endpoints). */
  places: Place[];
  /** Live mode only: full search on Enter or the search button. */
  search?: (query: string) => Promise<Place[]>;
  /** Live mode only: suggestions while typing, asked after a pause. */
  suggest?: (query: string, near: LonLat | null, signal?: AbortSignal) => Promise<Place[]>;
  /** Suggestions near here come first (the other endpoint, when chosen). */
  near?: LonLat | null;
  value: Place | null;
  onChange: (place: Place | null) => void;
}

type Found =
  | { status: "idle" }
  | { status: "loading"; kind: "suggest" | "search" }
  | { status: "done"; kind: "suggest" | "search"; places: Place[] }
  | { status: "error"; message: string };

/** Wait this long after the last keystroke before asking for suggestions. */
export const SUGGEST_DELAY_MS = 300;

export default function LocationField({ label, icon, places, search, suggest, near = null, value, onChange }: Props) {
  const [text, setText] = useState(value?.name ?? "");
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<Found>({ status: "idle" });
  const [active, setActive] = useState(-1);
  const listId = useId();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef<AbortController | null>(null);
  const nearRef = useRef(near);
  nearRef.current = near;

  useEffect(() => {
    setText(value?.name ?? "");
  }, [value]);

  const stop = () => {
    if (timer.current) clearTimeout(timer.current);
    pending.current?.abort();
    timer.current = null;
    pending.current = null;
  };
  useEffect(() => stop, []);

  const query = text.trim();
  const live = !!search;
  const matches = live
    ? found.status === "done"
      ? found.places
      : []
    : places.filter((p) => !query || p.id === value?.id || `${p.name} ${p.detail}`.toLowerCase().includes(query.toLowerCase()));

  const choose = (p: Place) => {
    stop();
    onChange(p);
    setText(p.name);
    setOpen(false);
    setActive(-1);
  };

  const fetchSuggestions = (q: string) => {
    stop();
    if (!suggest || q.length < 3) {
      setFound({ status: "idle" });
      setOpen(false);
      return;
    }
    timer.current = setTimeout(async () => {
      const controller = new AbortController();
      pending.current = controller;
      setFound({ status: "loading", kind: "suggest" });
      setOpen(true);
      try {
        const result = await suggest(q, nearRef.current, controller.signal);
        if (controller.signal.aborted) return;
        setFound({ status: "done", kind: "suggest", places: result });
        setActive(-1);
      } catch (e) {
        if (controller.signal.aborted || (e as Error).name === "AbortError") return;
        setFound({ status: "error", message: (e as Error).message });
      }
    }, SUGGEST_DELAY_MS);
  };

  const run = async () => {
    if (!search) return;
    stop();
    setOpen(true);
    setActive(-1);
    if (query.length < 3) {
      setFound({ status: "error", message: "Type at least three characters." });
      return;
    }
    setFound({ status: "loading", kind: "search" });
    try {
      setFound({ status: "done", kind: "search", places: await search(query) });
    } catch (e) {
      setFound({ status: "error", message: (e as Error).message });
    }
  };

  const loading = found.status === "loading";
  const optionId = (i: number) => `${listId}-${i}`;

  return (
    <div className={`relative ${open ? "z-40" : ""}`}>
      <label className="flex items-center gap-3 rounded-xl px-3 py-2 pr-12 focus-within:bg-white focus-within:ring-2 focus-within:ring-primary/30">
        {icon === "start" ? (
          <span className="h-3 w-3 shrink-0 rounded-full border-[3px] border-primary bg-white" aria-hidden />
        ) : (
          <MapPin size={14} className="shrink-0 text-navy" aria-hidden />
        )}
        <span className="sr-only">{label}</span>
        <input
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && active >= 0 ? optionId(active) : undefined}
          aria-invalid={!value && query.length > 0}
          autoComplete="off"
          className="w-full min-w-0 bg-transparent text-[14px] text-navy outline-none placeholder:text-slate-400"
          placeholder={live ? `${label}: start typing an address` : label}
          value={text}
          onFocus={(e) => {
            e.target.select();
            if (!live || found.status !== "idle") setOpen(true);
          }}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onChange={(e) => {
            const next = e.target.value;
            setText(next);
            setActive(-1);
            if (live) {
              if (value && next !== value.name) onChange(null);
              fetchSuggestions(next.trim());
              return;
            }
            setOpen(true);
            const exact = places.find((p) => p.name.toLowerCase() === next.trim().toLowerCase());
            onChange(exact ?? null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              if (!matches.length) return;
              e.preventDefault();
              setOpen(true);
              // -1 is the text itself; moving past either end wraps through it.
              const n = matches.length;
              setActive((i) => (e.key === "ArrowDown" ? (i + 1 >= n ? -1 : i + 1) : i - 1 < -1 ? n - 1 : i - 1));
            } else if (e.key === "Enter") {
              e.preventDefault();
              if (open && active >= 0 && matches[active]) choose(matches[active]);
              else if (live) void run();
              else if (matches[0]) choose(matches[0]);
            } else if (e.key === "Escape") {
              setOpen(false);
              setActive(-1);
            }
          }}
        />
        {live && (
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => void run()}
            aria-label={`Search ${label.toLowerCase()}`}
            className="shrink-0 rounded-md p-1 text-slate-400 hover:text-primary"
          >
            {loading ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />}
          </button>
        )}
      </label>
      {open && (
        <ul id={listId} role="listbox" aria-label={`${label} suggestions`} className="scrollbar-thin absolute left-0 right-0 top-full z-30 mt-1 max-h-72 overflow-y-auto rounded-xl bg-white p-1 shadow-panel ring-1 ring-slate-100">
          {matches.map((p, i) => (
            <li
              key={`${p.id}-${i}`}
              id={optionId(i)}
              role="option"
              aria-selected={i === active || (active < 0 && p.id === value?.id)}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(p)}
              className={`flex cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 ${i === active ? "bg-ice" : ""}`}
            >
              <MapPin size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden />
              <div className="min-w-0">
                <div className="truncate text-[13px] font-medium text-navy">{p.name}</div>
                {p.detail && <div className="truncate text-xs text-slate-500">{p.detail}</div>}
              </div>
            </li>
          ))}
          {loading && matches.length === 0 && <li className="px-2.5 py-2 text-xs text-slate-500">{found.kind === "search" ? "Searching…" : "Looking for matches…"}</li>}
          {found.status === "error" && <li className="px-2.5 py-2 text-xs text-red-700">{found.message}</li>}
          {matches.length === 0 && (live ? found.status === "done" : true) && (
            <li className="px-2.5 py-2 text-xs text-slate-500">
              {live
                ? found.status === "done" && found.kind === "suggest"
                  ? `No suggestions for “${query}”. Keep typing, or press Enter for a full search.`
                  : `No US match for “${query}”. Try a fuller address or the nearest town.`
                : `No demo location matches “${query}”.`}
            </li>
          )}
          <li className="mt-1 border-t border-slate-100 px-2.5 pt-2 pb-1 text-[11px] leading-snug text-slate-400">
            {live
              ? found.status === "done" && found.kind === "search"
                ? "Full search by the backend geocoder, limited to the United States."
                : "Suggestions by Photon (OpenStreetMap), limited to the United States. Not listed? Press Enter for a full search."
              : "Offline demo: only the two Stowe locations are available. Switch to Live for address search."}
          </li>
        </ul>
      )}
    </div>
  );
}
