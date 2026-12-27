import { StrictMode, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { createDemoServices } from "./services/demo";
import { createLiveServices } from "./services/live";
import type { Services } from "./services/types";

// Live is the default; the offline Stowe demo is only used when chosen (?mode=demo or the header switch).
function Root() {
  const [mode, setMode] = useState<Services["mode"]>(new URLSearchParams(location.search).get("mode") === "demo" ? "demo" : "live");
  const services = useMemo(() => (mode === "demo" ? createDemoServices() : createLiveServices(import.meta.env.VITE_API_BASE ?? "")), [mode]);
  const change = (m: Services["mode"]) => {
    const url = new URL(location.href);
    if (m === "demo") url.searchParams.set("mode", "demo");
    else url.searchParams.delete("mode");
    history.replaceState(null, "", url);
    setMode(m);
  };
  return <App key={mode} services={services} onMode={change} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
