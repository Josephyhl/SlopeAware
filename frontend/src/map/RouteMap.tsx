import { AttributionControl, type GeoJSONSource, Map as MlMap, type MapLayerMouseEvent, Marker, setWorkerUrl, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { Crosshair, Layers, Minus, Palette, Plus } from "lucide-react";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { coverageCategory, type JudgedSection, type Span } from "../lib/coverage";
import { bounds, nearestDistance, pointAt, sliceLine } from "../lib/geo";
import type { Hover } from "../lib/hover";
import { CATEGORY, type Category, categoryShare, OVERLAYS, type Overlay } from "../lib/road";
import { SURFACE_CATEGORY, type SurfaceOverlay } from "../lib/surface";
import type { RoadData } from "../services/types";
import type { LonLat, ProfileSample, Route, Segment } from "../types";
import HoverCard from "./HoverCard";
import { hoverInfo } from "./hoverInfo";
import { ATTRIBUTION, type Basemap, OSM_STYLE, loadMinimalStyle } from "./styles";

// Vite moves MapLibre out of its folder, so point it at a bundled copy of its worker.
setWorkerUrl(workerUrl);

export const SEVERITY_COLORS = { low: "#0D9488", moderate: "#F59E0B", high: "#DC2626" };

interface Props {
  route: Route | null;
  segments: Segment[] | null;
  road: RoadData | null;
  /** Reconstructed surface along the route, for the estimate overlays. */
  profile: ProfileSample[] | null;
  /** Where the legend sits, clear of the side panel. */
  legend: { top?: number; bottom?: number; left: number };
  selectedSegment: number | null;
  hover: Hover;
  /** A stretch chosen in a list, such as the final approach. */
  range?: Span | null;
  focus: { coordinates: LonLat[]; nonce: number } | null;
  padding: { top: number; right: number; bottom: number; left: number };
  attributionBottom: number;
  onSelectSegment: (id: number | null) => void;
  /** False in live analyses, where no demand estimate exists. */
  demand?: boolean;
  /** Live analyses: how each section was judged. */
  sections?: JudgedSection[] | null;
  /** Stretches without a result, or with one per assumed material only, dashed on top of any overlay. */
  gaps?: { startM: number; endM: number; label: string }[] | null;
  /** Legend text for the dashed gaps. */
  gapLabel?: string;
  /** Experimental simulator: stretches exceeded in many trials, drawn over the route. */
  hotspots?: { startM: number; endM: number; rate: number }[] | null;
  /** The map centre after each move, so address suggestions can prefer what is on screen. */
  onView?: (center: LonLat) => void;
}

const empty = { type: "FeatureCollection" as const, features: [] };
const isSurface = (o: Overlay): o is SurfaceOverlay => o === "snow" || o === "ice" || o === "surface";

/** Runs of equal category between consecutive profile samples. */
export function surfaceRuns(profile: ProfileSample[], overlay: SurfaceOverlay) {
  const of = SURFACE_CATEGORY[overlay];
  const runs: { startM: number; endM: number; category: Category }[] = [];
  for (let i = 0; i < profile.length - 1; i++) {
    const c = of(profile[i + 1].surface);
    const last = runs[runs.length - 1];
    if (last && last.category.key === c.key) last.endM = profile[i + 1].distanceM;
    else runs.push({ startM: profile[i].distanceM, endM: profile[i + 1].distanceM, category: c });
  }
  return runs;
}
const lineFeature = (coordinates: LonLat[], properties = {}) => ({
  type: "Feature" as const,
  geometry: { type: "LineString" as const, coordinates },
  properties,
});

function markerElement(kind: "start" | "end") {
  const el = document.createElement("div");
  el.className = kind === "start" ? "marker-start" : "marker-end";
  el.setAttribute("aria-label", kind === "start" ? "Start" : "Destination");
  return el;
}

export default function RouteMap(props: Props) {
  const { route, segments, road, selectedSegment, hover: pointed, focus } = props;
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const markers = useRef<Marker[]>([]);
  const latest = useRef(props);
  latest.current = props;
  const [basemap, setBasemap] = useState<Basemap>("minimal");
  const [styleError, setStyleError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  /** Pointer position over the route, in map pixels, and the distance along it. */
  const [hover, setHover] = useState<{ x: number; y: number; d: number } | null>(null);
  const demand = props.demand ?? true;
  const [overlay, setOverlay] = useState<Overlay>(demand ? "demand" : "surface");
  const [menuOpen, setMenuOpen] = useState(false);
  const overlayRef = useRef(overlay);
  overlayRef.current = overlay;

  const routeData = useCallback(() => {
    const r = latest.current.route;
    return r ? { type: "FeatureCollection" as const, features: [lineFeature(r.coordinates)] } : empty;
  }, []);
  const segmentData = useCallback(() => {
    const s = latest.current.segments;
    return s
      ? {
          type: "FeatureCollection" as const,
          features: s.map((seg) => lineFeature(seg.coordinates, { id: seg.id, severity: seg.severity })),
        }
      : empty;
  }, []);

  const roadData = useCallback(() => {
    const { route: r, road: rd, profile } = latest.current;
    const mode = overlayRef.current;
    if (!r || mode === "demand") return empty;
    if (isSurface(mode))
      return profile
        ? {
            type: "FeatureCollection" as const,
            features: surfaceRuns(profile, mode).map((x) =>
              lineFeature(sliceLine(r.coordinates, r.distanceAlongM, x.startM, x.endM), { color: x.category.color, unknown: x.category.unknown }),
            ),
          }
        : empty;
    if (mode === "coverage")
      return { type: "FeatureCollection" as const, features: (latest.current.sections ?? []).map((s) => lineFeature(sliceLine(r.coordinates, r.distanceAlongM, s.startM, s.endM), { color: coverageCategory(s).color, unknown: false })) };
    if (!rd) return empty;
    return {
      type: "FeatureCollection" as const,
      features: rd.intervals.map((i) => {
        const c = CATEGORY[mode](i);
        return lineFeature(sliceLine(r.coordinates, r.distanceAlongM, i.startM, i.endM), { color: c.color, unknown: c.unknown });
      }),
    };
  }, []);

  const gapData = useCallback(() => {
    const { route: r, gaps } = latest.current;
    if (!r || !gaps?.length) return empty;
    return { type: "FeatureCollection" as const, features: gaps.map((g) => lineFeature(sliceLine(r.coordinates, r.distanceAlongM, g.startM, g.endM), { label: g.label })) };
  }, []);

  const rangeData = useCallback(() => {
    const { route: r, range } = latest.current;
    return r && range ? lineFeature(sliceLine(r.coordinates, r.distanceAlongM, range.startM, range.endM)) : empty;
  }, []);

  const hotspotData = useCallback(() => {
    const { route: r, hotspots } = latest.current;
    if (!r || !hotspots?.length) return empty;
    // A stop is a point: draw 30 m around it so it shows as a short bar.
    const span = (h: { startM: number; endM: number }) => (h.endM - h.startM < 30 ? [Math.max(0, h.startM - 15), h.endM + 15] : [h.startM, h.endM]);
    return { type: "FeatureCollection" as const, features: hotspots.map((h) => lineFeature(sliceLine(r.coordinates, r.distanceAlongM, span(h)[0], span(h)[1]), { high: h.rate >= 0.5 })) };
  }, []);

  const showOverlay = useCallback((m: MlMap) => {
    const demand = overlayRef.current === "demand";
    m.setLayoutProperty("segments", "visibility", demand ? "visible" : "none");
    (m.getSource("road") as GeoJSONSource | undefined)?.setData(roadData());
  }, [roadData]);

  const addLayers = useCallback(
    (m: MlMap) => {
      m.addSource("route", { type: "geojson", data: routeData() });
      m.addSource("segments", { type: "geojson", data: segmentData() });
      m.addSource("road", { type: "geojson", data: roadData() });
      m.addSource("range", { type: "geojson", data: rangeData() });
      m.addSource("gaps", { type: "geojson", data: gapData() });
      m.addSource("hotspots", { type: "geojson", data: hotspotData() });
      m.addSource("cursor", { type: "geojson", data: empty });
      m.addLayer({ id: "range", type: "line", source: "range", layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#123B68", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 14, 16, 24], "line-opacity": 0.35 } });
      m.addLayer({ id: "route-casing", type: "line", source: "route", layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 7, 16, 13] } });
      m.addLayer({ id: "route-line", type: "line", source: "route", layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#2563EB", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 4, 16, 8] } });
      m.addLayer({
        id: "segments",
        type: "line",
        source: "segments",
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: {
          "line-color": ["match", ["get", "severity"], "high", SEVERITY_COLORS.high, "moderate", SEVERITY_COLORS.moderate, SEVERITY_COLORS.low],
          "line-width": ["interpolate", ["linear"], ["zoom"], 10, 4, 16, 8],
        },
      });
      m.addLayer({ id: "segment-selected", type: "line", source: "segments", filter: ["==", ["get", "id"], -1], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#123B68", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 9, 16, 15], "line-opacity": 0.35 } }, "segments");
      const width = ["interpolate", ["linear"], ["zoom"], 10, 4, 16, 8] as unknown as number;
      m.addLayer({ id: "road-known", type: "line", source: "road", filter: ["==", ["get", "unknown"], false], layout: { "line-join": "round", "line-cap": "butt" }, paint: { "line-color": ["get", "color"], "line-width": width } });
      m.addLayer({ id: "road-unknown-base", type: "line", source: "road", filter: ["==", ["get", "unknown"], true], paint: { "line-color": "#F1F5F9", "line-width": width } });
      m.addLayer({ id: "road-unknown", type: "line", source: "road", filter: ["==", ["get", "unknown"], true], paint: { "line-color": ["get", "color"], "line-width": width, "line-dasharray": [1, 1] } });
      m.addLayer({ id: "gaps", type: "line", source: "gaps", paint: { "line-color": "#0F172A", "line-opacity": 0.8, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 2, 16, 3], "line-dasharray": [2, 2] } });
      m.addLayer({ id: "hotspots", type: "line", source: "hotspots", layout: { "line-cap": "round" }, paint: { "line-color": ["case", ["get", "high"], "#DC2626", "#F59E0B"], "line-width": ["interpolate", ["linear"], ["zoom"], 10, 6, 16, 11] } });
      m.addLayer({ id: "cursor", type: "circle", source: "cursor", paint: { "circle-radius": 6, "circle-color": "#ffffff", "circle-stroke-color": "#123B68", "circle-stroke-width": 3 } });
      const sel = latest.current.selectedSegment;
      m.setFilter("segment-selected", ["==", ["get", "id"], sel ?? -1]);
      showOverlay(m);
    },
    [routeData, segmentData, roadData, rangeData, gapData, hotspotData, showOverlay],
  );

  const fit = useCallback((animate = true) => {
    const m = map.current;
    const r = latest.current.route;
    if (!m || !r) return;
    m.fitBounds(bounds(r.coordinates), { padding: latest.current.padding, duration: animate ? 700 : 0, maxZoom: 15 });
  }, []);

  useEffect(() => {
    if (!container.current) return;
    const m = new MlMap({
      container: container.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#f3f2ee" } }] },
      center: [-72.736, 44.498],
      zoom: 11.5,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    m.addControl(new AttributionControl({ compact: true, customAttribution: ATTRIBUTION }), "bottom-right");
    m.touchZoomRotate.disableRotation();
    map.current = m;
    m.on("style.load", () => {
      if (!m.getSource("route")) addLayers(m);
      setReady(true);
    });
    // Keep the route framed until the user moves the map, since the canvas can resize after load.
    let moved = false;
    m.on("dragstart", () => (moved = true));
    m.on("zoomstart", (e) => {
      if (e.originalEvent) moved = true;
    });
    m.on("resize", () => !moved && fit(false));
    const report = () => {
      const c = m.getCenter();
      latest.current.onView?.([c.lng, c.lat]);
    };
    m.on("moveend", report);
    m.once("load", report);
    m.once("load", () => fit(false));
    // OSM attribution guidelines allow collapsing it after five seconds; phones need the room.
    const collapse = setTimeout(() => {
      if (window.innerWidth < 768) m.getContainer().querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
    }, 5000);

    const hoverTargets = ["route-line", "segments", "road-known", "road-unknown-base"];
    const onMove = (e: MapLayerMouseEvent) => {
      const r = latest.current.route;
      if (!r) return;
      m.getCanvas().style.cursor = latest.current.segments ? "pointer" : "";
      const d = nearestDistance(r.coordinates, r.distanceAlongM, [e.lngLat.lng, e.lngLat.lat]);
      latest.current.hover.set(d);
      setHover(latest.current.profile ? { x: e.point.x, y: e.point.y, d } : null);
    };
    const onLeave = () => {
      m.getCanvas().style.cursor = "";
      latest.current.hover.set(null);
      setHover(null);
    };
    m.on("dragstart", () => setHover(null));
    for (const id of hoverTargets) {
      m.on("mousemove", id, onMove);
      m.on("mouseleave", id, onLeave);
    }
    m.on("click", "segments", (e: MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.id;
      latest.current.onSelectSegment(typeof id === "number" ? id : null);
    });
    const selectAt = (e: MapLayerMouseEvent) => {
      const { route: r, segments: segs } = latest.current;
      if (!r || !segs) return;
      const d = nearestDistance(r.coordinates, r.distanceAlongM, [e.lngLat.lng, e.lngLat.lat]);
      latest.current.onSelectSegment(segs.find((s) => d >= s.startM && d <= s.endM)?.id ?? null);
    };
    m.on("click", "road-known", selectAt);
    m.on("click", "road-unknown-base", selectAt);
    return () => {
      clearTimeout(collapse);
      m.remove();
    };
  }, [addLayers, fit]);

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const controller = new AbortController();
    setStyleError(null);
    const apply = (style: StyleSpecification) => {
      setReady(false);
      m.setStyle(style, { diff: false });
    };
    if (basemap === "osm") apply(OSM_STYLE);
    else
      loadMinimalStyle(controller.signal)
        .then(apply)
        .catch((error: Error) => {
          if (controller.signal.aborted) return;
          setStyleError("The minimal basemap could not load, so the OpenStreetMap layer is shown instead.");
          console.warn(error);
          setBasemap("osm");
        });
    return () => controller.abort();
  }, [basemap]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("route") as GeoJSONSource | undefined)?.setData(routeData());
    for (const marker of markers.current) marker.remove();
    markers.current = [];
    if (route) {
      markers.current = [
        new Marker({ element: markerElement("start") }).setLngLat(route.coordinates[0]).addTo(m),
        new Marker({ element: markerElement("end"), anchor: "bottom" }).setLngLat(route.coordinates[route.coordinates.length - 1]).addTo(m),
      ];
    }
  }, [route, ready, routeData]);

  useEffect(() => {
    if (route) fit(false);
  }, [route, fit]);

  // Reframe once the legend appears so it does not cover the route.
  const analyzed = segments !== null;
  useEffect(() => {
    if (analyzed) fit();
  }, [analyzed, fit]);

  useEffect(() => {
    if (!focus) return;
    // Leave room for the segment card, when it is open beside the map controls.
    const { padding: pad, selectedSegment: card } = latest.current;
    const room = card === null ? {} : window.innerWidth >= 768 ? { right: pad.right + 300 } : { top: pad.top + 280 };
    map.current?.fitBounds(bounds(focus.coordinates), { padding: { ...pad, ...room }, maxZoom: 15, duration: 600 });
  }, [focus]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("segments") as GeoJSONSource | undefined)?.setData(segmentData());
  }, [segments, ready, segmentData]);

  useEffect(() => {
    const m = map.current;
    if (m && ready && m.getLayer("segments")) showOverlay(m);
  }, [overlay, road, route, props.profile, props.sections, ready, showOverlay]);

  useEffect(() => {
    if (ready) (map.current?.getSource("range") as GeoJSONSource | undefined)?.setData(rangeData());
  }, [props.range, route, ready, rangeData]);

  useEffect(() => {
    if (ready) (map.current?.getSource("gaps") as GeoJSONSource | undefined)?.setData(gapData());
  }, [props.gaps, route, ready, gapData]);

  useEffect(() => {
    if (ready) (map.current?.getSource("hotspots") as GeoJSONSource | undefined)?.setData(hotspotData());
  }, [props.hotspots, route, ready, hotspotData]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !m.getLayer("segment-selected")) return;
    m.setFilter("segment-selected", ["==", ["get", "id"], selectedSegment ?? -1]);
  }, [selectedSegment, ready]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const source = m.getSource("cursor") as GeoJSONSource | undefined;
    if (!source) return;
    const draw = () => {
      const d = pointed.get();
      source.setData(
        route && d !== null
          ? { type: "Feature", geometry: { type: "Point", coordinates: pointAt(route.coordinates, route.distanceAlongM, d) }, properties: {} }
          : empty,
      );
    };
    draw();
    return pointed.subscribe(draw);
  }, [pointed, route, ready]);

  const info = useMemo(
    () => (hover && props.profile ? hoverInfo(hover.d, props.profile, segments, props.road, demand, props.sections) : null),
    [hover, props.profile, segments, props.road, demand, props.sections],
  );
  // Beside the pointer, flipped to stay inside the map.
  const card = (() => {
    if (!hover || !info) return null;
    const w = container.current?.clientWidth ?? 0;
    const h = container.current?.clientHeight ?? 0;
    const W = 248;
    const H = 250;
    const left = hover.x + 16 + W > w - 8 ? hover.x - 16 - W : hover.x + 16;
    const top = hover.y + 16 + H > h - 8 ? Math.max(8, hover.y - 16 - H) : hover.y + 16;
    return { left, top };
  })();

  return (
    <div className="absolute inset-0" style={{ "--attrib-bottom": `${props.attributionBottom}px` } as React.CSSProperties}>
      <div ref={container} style={{ position: "absolute", inset: 0 }} data-testid="map" />
      {info && card && (
        <div className="pointer-events-none absolute z-20" style={card}>
          <HoverCard info={info} />
        </div>
      )}
      <div className="pointer-events-none absolute right-3 top-3 flex flex-col gap-2 md:right-4 md:top-4">
        <div className="pointer-events-auto flex flex-col overflow-hidden rounded-xl bg-white shadow-float">
          <MapButton label="Zoom in" onClick={() => map.current?.zoomIn()}><Plus size={18} /></MapButton>
          <div className="h-px bg-slate-100" />
          <MapButton label="Zoom out" onClick={() => map.current?.zoomOut()}><Minus size={18} /></MapButton>
        </div>
        <div className="pointer-events-auto overflow-hidden rounded-xl bg-white shadow-float">
          <MapButton label="Recenter on route" onClick={() => fit()} disabled={!route}><Crosshair size={18} /></MapButton>
        </div>
        <div className="pointer-events-auto relative">
          <div className="overflow-hidden rounded-xl bg-white shadow-float">
            <MapButton label="Map overlay" onClick={() => setMenuOpen(!menuOpen)} disabled={!segments} active={menuOpen}>
              <Palette size={18} />
            </MapButton>
          </div>
          {menuOpen && segments && (
            <div role="radiogroup" aria-label="Map overlay" className="absolute right-12 top-0 w-52 rounded-xl bg-white p-1 shadow-float">
              {OVERLAYS.filter((o) => (demand || o.id !== "demand") && (props.sections || o.id !== "coverage")).map((o) => (
                <button
                  key={o.id}
                  type="button"
                  role="radio"
                  aria-checked={overlay === o.id}
                  onClick={() => {
                    setOverlay(o.id);
                    setMenuOpen(false);
                  }}
                  className={`block w-full rounded-lg px-3 py-1.5 text-left text-[13px] ${overlay === o.id ? "bg-ice font-medium text-primary" : "text-navy hover:bg-canvas"}`}
                >
                  {o.label}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="pointer-events-auto overflow-hidden rounded-xl bg-white shadow-float">
          <MapButton
            label={basemap === "minimal" ? "Switch to OpenStreetMap standard" : "Switch to minimal basemap"}
            onClick={() => setBasemap(basemap === "minimal" ? "osm" : "minimal")}
            active={basemap === "osm"}
          >
            <Layers size={18} />
          </MapButton>
        </div>
      </div>
      {segments && <Legend overlay={overlay} road={road} profile={props.profile} sections={props.sections ?? null} gaps={props.gaps?.length ? (props.gapLabel ?? "No result, or only per material") : null} hotspots={!!props.hotspots?.length} style={props.legend} />}
      {styleError && (
        <div role="status" className="absolute left-1/2 top-3 -translate-x-1/2 rounded-full bg-white px-4 py-2 text-xs text-slate-600 shadow-float">
          {styleError}
        </div>
      )}
    </div>
  );
}

const DEMAND: Category[] = (["low", "moderate", "high"] as const).map((k) => ({ key: k, label: k[0].toUpperCase() + k.slice(1), color: SEVERITY_COLORS[k], unknown: false }));

const Legend = memo(function Legend({ overlay, road, profile, sections, gaps, hotspots, style }: { overlay: Overlay; road: RoadData | null; profile: ProfileSample[] | null; sections: JudgedSection[] | null; gaps: string | null; hotspots: boolean; style: Props["legend"] }) {
  const items =
    overlay === "demand"
      ? DEMAND
      : isSurface(overlay)
        ? profile
          ? categoryShare(surfaceRuns(profile, overlay), (x) => x.category)
          : []
        : overlay === "coverage"
          ? categoryShare(sections ?? [], coverageCategory)
          : road
            ? categoryShare(road.intervals, CATEGORY[overlay])
            : [];
  const ranged = isSurface(overlay) && overlay !== "surface" && profile?.some((s) => s.surface.snowRange !== null);
  const title = OVERLAYS.find((o) => o.id === overlay)!.label;
  return (
    <div aria-label="Map legend" className="pointer-events-none absolute max-w-[220px] rounded-xl bg-white/95 px-3 py-2 shadow-float backdrop-blur" style={style}>
      <div className="mb-1 flex items-center justify-between gap-3 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
        {title}
        <span className={`whitespace-nowrap rounded-full px-1.5 normal-case tracking-normal ${overlay === "demand" ? "bg-amber-50 text-amber-800" : "bg-ice text-primary"}`}>
          {overlay === "demand" ? "Demo" : isSurface(overlay) ? "Estimate" : overlay === "coverage" ? "Model · simulator" : overlay === "winter" ? "VTrans · OSM" : "OSM"}
        </span>
      </div>
      {ranged && <div className="mb-1 text-[11px] text-slate-500">Upper end of the maintenance range</div>}
      <ul className="space-y-0.5">
        {items.map((c) => (
          <li key={c.key} className={`flex items-center gap-2 text-xs ${c.unknown ? "italic text-slate-400" : "text-slate-600"}`}>
            <svg width="18" height="6" aria-hidden>
              <line x1="0" y1="3" x2="18" y2="3" stroke={c.color} strokeWidth="4" strokeDasharray={c.unknown ? "4 4" : undefined} />
            </svg>
            {c.label}
          </li>
        ))}
        {gaps && (
          <li className="flex items-center gap-2 border-t border-slate-100 pt-0.5 text-xs text-slate-600">
            <svg width="18" height="6" aria-hidden>
              <line x1="0" y1="3" x2="18" y2="3" stroke="#0F172A" strokeWidth="2.5" strokeDasharray="4 3" />
            </svg>
            {gaps}
          </li>
        )}
        {hotspots && (
          <li className="flex items-center gap-2 text-xs text-slate-600">
            <svg width="18" height="6" aria-hidden>
              <line x1="0" y1="3" x2="9" y2="3" stroke="#F59E0B" strokeWidth="5" />
              <line x1="9" y1="3" x2="18" y2="3" stroke="#DC2626" strokeWidth="5" />
            </svg>
            Simulated critical section
          </li>
        )}
      </ul>
    </div>
  );
});

function MapButton(props: { label: string; onClick: () => void; disabled?: boolean; active?: boolean; children: React.ReactNode }) {
  return (
    <button
      type="button"
      title={props.label}
      aria-label={props.label}
      aria-pressed={props.active}
      disabled={props.disabled}
      onClick={props.onClick}
      className={`grid h-10 w-10 place-items-center text-navy transition-colors hover:bg-ice disabled:opacity-40 ${props.active ? "bg-ice text-primary" : ""}`}
    >
      {props.children}
    </button>
  );
}
