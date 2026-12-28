import type { ReactNode } from "react";
import { Logo, ModeSwitch, Nav, type Tab } from "./Header";
import type { Services } from "../services/types";

interface LayoutProps {
  mode: Services["mode"];
  onMode?: (m: Services["mode"]) => void;
  tab: Tab;
  onTab: (t: Tab) => void;
  /** Details of the selected segment, floating over the map. */
  card: ReactNode;
  children: ReactNode;
}

/** Side panel on the left, elevation profile along the bottom of the map. */
export function DesktopLayout({ mode, onMode, tab, onTab, card, children, profile, profileOpen }: LayoutProps & { profile: ReactNode; profileOpen: boolean }) {
  return (
    <>
      <aside className="absolute z-10 bottom-4 left-4 top-4 flex w-[396px] flex-col overflow-hidden rounded-3xl bg-white shadow-panel">
        <div className="space-y-3 px-5 pb-3 pt-4">
          <div className="flex items-center justify-between">
            <Logo />
            <ModeSwitch mode={mode} onMode={onMode} />
          </div>
          <Nav tab={tab} onTab={onTab} />
        </div>
        <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-5 pb-5 pt-1">{children}</div>
      </aside>
      <div className={`absolute z-10 bottom-4 left-[428px] right-4 rounded-2xl bg-white shadow-panel transition-[height] duration-200 ${profileOpen ? "h-[232px]" : "h-[46px]"}`}>{profile}</div>
      {card && <div className="absolute z-20 right-[72px] top-4">{card}</div>}
    </>
  );
}

/** A sheet over the map that opens to most of the screen. */
export function MobileLayout({ mode, onMode, tab, onTab, card, children, open, onOpen }: LayoutProps & { open: boolean; onOpen: (open: boolean) => void }) {
  return (
    <>
      <div className="absolute z-10 left-3 top-3 flex items-center gap-2 rounded-2xl bg-white/95 px-3 py-2 shadow-float backdrop-blur">
        <Logo />
        <ModeSwitch mode={mode} onMode={onMode} />
      </div>
      {card && <div className="absolute z-20 left-3 top-16">{card}</div>}
      <section
        aria-label="Route panel"
        className={`absolute z-20 inset-x-0 bottom-0 flex flex-col rounded-t-3xl bg-white shadow-panel transition-[height] duration-300 ${open ? "h-[86%]" : "h-[300px]"}`}
      >
        <button type="button" onClick={() => onOpen(!open)} aria-expanded={open} aria-label={open ? "Collapse panel" : "Expand panel"} className="flex justify-center pb-1 pt-2.5">
          <span className="h-1.5 w-10 rounded-full bg-slate-300" />
        </button>
        <div className="px-4 pb-3">
          <Nav
            tab={tab}
            onTab={(t) => {
              onTab(t);
              onOpen(true);
            }}
          />
        </div>
        <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-4 pb-[max(1rem,env(safe-area-inset-bottom))]">{children}</div>
      </section>
    </>
  );
}
