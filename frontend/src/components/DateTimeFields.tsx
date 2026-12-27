import { CalendarDays, Check, ChevronLeft, ChevronRight, Clock } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";

// Dates are "YYYY-MM-DD" and times "HH:mm", both wall-clock in the route's time zone, so plain
// string comparison orders them. The labels are always English with AM/PM, whatever the browser
// locale, unlike the native date and time inputs.

const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
const pad = (n: number) => String(n).padStart(2, "0");
const iso = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`;
const parts = (date: string) => date.split("-").map(Number) as [number, number, number];

export function formatDate(date: string) {
  const [y, m, d] = parts(date);
  return new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric", year: "numeric" }).format(new Date(Date.UTC(y, m - 1, d)));
}

/** "16:00" → "4:00 PM". */
export function formatTime(time: string) {
  const [h, m] = time.split(":").map(Number);
  return `${h % 12 || 12}:${pad(m)} ${h < 12 ? "AM" : "PM"}`;
}

const monthTitle = (y: number, m: number) => new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "long", year: "numeric" }).format(new Date(Date.UTC(y, m, 1)));

const BUTTON = "flex w-full min-w-0 items-center gap-2 rounded-lg bg-white px-2.5 py-1.5 text-left text-[13px] font-medium text-navy ring-1 ring-slate-200 outline-none transition hover:ring-slate-300 focus-visible:ring-2 focus-visible:ring-primary/40";

/** Open state, viewport position and dismissal for a popover anchored to a button. */
function usePopover(width: number) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);

  // The panels scroll and clip, so the popover is fixed to the viewport, below the field or above it if there is no room.
  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const place = () => {
      const r = button.current!.getBoundingClientRect();
      const h = pop.current?.offsetHeight ?? 320;
      const w = Math.max(width, r.width);
      const below = r.bottom + 6 + h <= window.innerHeight - 8;
      setPos({ top: below ? r.bottom + 6 : Math.max(8, r.top - 6 - h), left: Math.min(Math.max(8, r.left), window.innerWidth - w - 8), width: w });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, width]);

  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!pop.current?.contains(t) && !button.current?.contains(t)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  const style = { top: pos?.top ?? -9999, left: pos?.left ?? -9999, width: pos?.width };
  return { open, setOpen, close, button, pop, style };
}

const POPOVER = "fixed z-[60] animate-fade-up rounded-2xl bg-white text-navy shadow-panel ring-1 ring-slate-100";

export function DateField({ value, min, max, onChange, label }: { value: string; min?: string; max?: string; onChange: (date: string) => void; label: string }) {
  const { open, setOpen, close, button, pop, style } = usePopover(280);
  const [view, setView] = useState(() => parts(value).slice(0, 2) as [number, number]);
  const id = useId();

  useEffect(() => {
    if (open) setView(parts(value).slice(0, 2) as [number, number]);
  }, [open, value]);

  const [vy, vm] = view;
  const first = new Date(Date.UTC(vy, vm - 1, 1)).getUTCDay();
  const days = new Date(Date.UTC(vy, vm, 0)).getUTCDate();
  const monthStart = iso(vy, vm - 1, 1);
  const monthEnd = iso(vy, vm - 1, days);
  const canPrev = !min || min < monthStart;
  const canNext = !max || max > monthEnd;
  const shift = (n: number) => {
    const d = new Date(Date.UTC(vy, vm - 1 + n, 1));
    setView([d.getUTCFullYear(), d.getUTCMonth() + 1]);
  };
  const today = min ?? value;

  return (
    <>
      <button ref={button} type="button" aria-label={`${label}: ${formatDate(value)}`} aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)} className={BUTTON}>
        <CalendarDays size={14} className="shrink-0 text-slate-400" aria-hidden />
        <span className="truncate tabular-nums">{formatDate(value)}</span>
      </button>
      {open &&
        createPortal(
          <div
            ref={pop}
            id={id}
            role="dialog"
            aria-label={`Choose ${label.toLowerCase()}`}
            style={style}
            className={`${POPOVER} p-3`}
          >
            <div className="mb-2 flex items-center justify-between">
              <button type="button" aria-label="Previous month" disabled={!canPrev} onClick={() => shift(-1)} className="grid h-7 w-7 place-items-center rounded-lg text-slate-500 hover:bg-canvas hover:text-navy disabled:pointer-events-none disabled:opacity-30">
                <ChevronLeft size={16} />
              </button>
              <span className="text-[13px] font-semibold">{monthTitle(vy, vm - 1)}</span>
              <button type="button" aria-label="Next month" disabled={!canNext} onClick={() => shift(1)} className="grid h-7 w-7 place-items-center rounded-lg text-slate-500 hover:bg-canvas hover:text-navy disabled:pointer-events-none disabled:opacity-30">
                <ChevronRight size={16} />
              </button>
            </div>
            <div className="grid grid-cols-7 gap-0.5 text-center">
              {WEEKDAYS.map((w) => (
                <span key={w} className="pb-1 text-[11px] font-medium text-slate-400">
                  {w}
                </span>
              ))}
              {Array.from({ length: first }, (_, i) => (
                <span key={`b${i}`} />
              ))}
              {Array.from({ length: days }, (_, i) => {
                const d = iso(vy, vm - 1, i + 1);
                const off = (!!min && d < min) || (!!max && d > max);
                const chosen = d === value;
                return (
                  <button
                    key={d}
                    type="button"
                    disabled={off}
                    aria-pressed={chosen}
                    aria-label={formatDate(d)}
                    onClick={() => {
                      onChange(d);
                      close();
                    }}
                    className={`h-8 rounded-lg text-[13px] tabular-nums transition ${chosen ? "bg-primary font-semibold text-white" : off ? "text-slate-300" : `hover:bg-ice ${d === today ? "font-semibold text-primary ring-1 ring-primary/30" : "text-navy"}`}`}
                  >
                    {i + 1}
                  </button>
                );
              })}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}

/** Times of day from `min` to `max` ("HH:mm", inclusive) every `stepMinutes`. */
export function timeOptions(stepMinutes: number, min = "00:00", max = "23:59") {
  const out: string[] = [];
  for (let t = 0; t < 24 * 60; t += stepMinutes) {
    const s = `${pad(Math.floor(t / 60))}:${pad(t % 60)}`;
    if (s >= min && s <= max) out.push(s);
  }
  return out;
}

export function TimeField({ value, options, onChange, label }: { value: string; options: string[]; onChange: (time: string) => void; label: string }) {
  const { open, setOpen, close, button, pop, style } = usePopover(132);
  const list = options.includes(value) ? options : [...options, value].sort();
  const [active, setActive] = useState(value);
  const id = useId();

  // Open on the chosen time, scrolled into the middle of the list.
  useLayoutEffect(() => {
    if (!open) return;
    setActive(value);
    const el = pop.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (el && pop.current) pop.current.scrollTop = el.offsetTop - pop.current.clientHeight / 2 + el.offsetHeight / 2;
    pop.current?.focus();
  }, [open, value, pop]);

  const pick = (t: string) => {
    onChange(t);
    close();
  };
  const onKey = (e: ReactKeyboardEvent) => {
    const i = list.indexOf(active);
    const go = (j: number) => {
      const t = list[Math.max(0, Math.min(list.length - 1, j))];
      setActive(t);
      pop.current?.querySelector<HTMLElement>(`[data-time="${t}"]`)?.scrollIntoView?.({ block: "nearest" });
    };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(list.length - 1);
    else if (e.key === "Enter" || e.key === " ") pick(active);
    else if (e.key === "Tab") setOpen(false);
    else return;
    e.preventDefault();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={`${label}: ${formatTime(value)}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className={BUTTON}
      >
        <Clock size={14} className="shrink-0 text-slate-400" aria-hidden />
        <span className="truncate tabular-nums">{formatTime(value)}</span>
      </button>
      {open &&
        createPortal(
          <div
            ref={pop}
            id={id}
            role="listbox"
            tabIndex={-1}
            aria-label={label}
            aria-activedescendant={`${id}-${active}`}
            onKeyDown={onKey}
            style={style}
            className={`${POPOVER} scrollbar-thin max-h-60 overflow-y-auto p-1 outline-none`}
          >
            {list.map((t) => {
              const chosen = t === value;
              return (
                <div
                  key={t}
                  id={`${id}-${t}`}
                  data-time={t}
                  role="option"
                  aria-selected={chosen}
                  onMouseEnter={() => setActive(t)}
                  onClick={() => pick(t)}
                  className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-[13px] tabular-nums ${chosen ? "bg-primary font-semibold text-white" : t === active ? "bg-ice text-navy" : "text-navy"}`}
                >
                  {formatTime(t)}
                  {chosen && <Check size={13} aria-hidden />}
                </div>
              );
            })}
          </div>,
          document.body,
        )}
    </>
  );
}

/**
 * A date and a time, split, for a "YYYY-MM-DDTHH:mm" value. Changing the date keeps the time when it
 * is still allowed on the new day and otherwise moves to the nearest allowed one.
 */
export function DateTimeFields({ value, min, max, stepMinutes = 60, onChange, label }: { value: string; min?: string; max?: string; stepMinutes?: number; onChange: (value: string) => void; label: string }) {
  const [date, time] = value.split("T");
  const bounds = (d: string) => timeOptions(stepMinutes, min && d === min.slice(0, 10) ? min.slice(11) : undefined, max && d === max.slice(0, 10) ? max.slice(11) : undefined);
  const pickDate = (d: string) => {
    const allowed = bounds(d);
    const t = allowed.includes(time) ? time : (allowed.find((x) => x >= time) ?? allowed[allowed.length - 1] ?? time);
    onChange(`${d}T${t}`);
  };
  return (
    <div className="grid min-w-0 flex-1 grid-cols-[1fr_auto] gap-1.5">
      <DateField label={`${label} date`} value={date} min={min?.slice(0, 10)} max={max?.slice(0, 10)} onChange={pickDate} />
      <div className="w-[104px]">
        <TimeField label={`${label} time`} value={time} options={bounds(date)} onChange={(t) => onChange(`${date}T${t}`)} />
      </div>
    </div>
  );
}
