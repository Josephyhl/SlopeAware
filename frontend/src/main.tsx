import { StrictMode, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { createLiveServices } from "./services/live";
import type { Services } from "./services/types";

// Live is the default; the offline Stowe demo is only used when chosen (?mode=demo or the header switch).
function Root() {
  const [mode, setMode] = useState<Services["mode"]>(new URLSearchParams(location.search).get("mode") === "demo" ? "demo" : "live");
  const [demo, setDemo] = useState<Services | null>(null);
  const [failed, setFailed] = useState(false);
  const live = useMemo(() => createLiveServices(import.meta.env.VITE_API_BASE ?? ""), []);
  // The demo's saved data is larger than the rest of the application, so live mode does not load it.
  useEffect(() => {
    if (mode !== "demo" || demo) return;
    setFailed(false);
    import("./services/demo").then((m) => setDemo(m.createDemoServices())).catch(() => setFailed(true));
  }, [mode, demo]);
  const change = (m: Services["mode"]) => {
    const url = new URL(location.href);
    if (m === "demo") url.searchParams.set("mode", "demo");
    else url.searchParams.delete("mode");
    history.replaceState(null, "", url);
    setMode(m);
  };
  const services = mode === "demo" ? demo : live;
  if (!services)
    return failed ? (
      <p role="alert" className="p-6 text-sm text-navy">
        The demo data could not be loaded. Reload the page to try again.
      </p>
    ) : null;
  return <App key={mode} services={services} onMode={change} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
