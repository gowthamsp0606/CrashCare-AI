'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2,
  Compass,
  Crosshair,
  Info,
  Layers,
  LocateFixed,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import type { RouteGeometry } from '@/types/crashcare';
import { hasValidCoords } from '@/utils/formatters';

export interface MapMarker {
  id: string;
  label: string;
  subtitle?: string;
  kind: 'incident' | 'ambulance' | 'hospital' | 'police' | 'fuel';
  latitude: number | null | undefined;
  longitude: number | null | undefined;
  eligible?: boolean;
  selected?: boolean;
  isSimulation?: boolean;
}

export interface MapRouteOverlay {
  id: string;
  label: string;
  fromLat: number;
  fromLon: number;
  toLat: number;
  toLon: number;
  distanceKm: number | null;
  etaMin: number | null;
  source: string;
  isLiveTraffic: boolean;
  geometry: RouteGeometry | null;
  tone?: 'ambulance' | 'hospital';
}

export interface WeatherOverlayInfo {
  condition: string;
  risk: string;
  tempC: number | null;
  precipitationMm: number | null;
  visibilityM: number | null;
  status: string;
}

interface TacticalCoordinateMapProps {
  markers: MapMarker[];
  routes?: MapRouteOverlay[];
  height?: number;
  title?: string;
  subtitle?: string;
  showLayerControls?: boolean;
  selectedMarkerId?: string | null;
  onSelectMarker?: (marker: MapMarker) => void;
  weatherOverlay?: WeatherOverlayInfo | null;
}

interface ClusterNode {
  id: string;
  x: number;
  y: number;
  lat: number;
  lon: number;
  items: MapMarker[];
}

const TILE_SIZE = 256;

function projectWorld(lat: number, lon: number, zoomLevel: number): { wx: number; wy: number } {
  const scale = TILE_SIZE * Math.pow(2, zoomLevel);
  const clampedLat = Math.max(-85.051128, Math.min(85.051128, lat));
  const sinLat = Math.sin((clampedLat * Math.PI) / 180);
  const wx = ((lon + 180) / 360) * scale;
  const wy = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
  return { wx, wy };
}

export function TacticalCoordinateMap({
  markers,
  routes = [],
  height = 420,
  title = 'Spatial Operations & Route Overlay',
  subtitle = 'Live OpenStreetMap basemap with OSRM road geometry (no live traffic).',
  showLayerControls = false,
  selectedMarkerId = null,
  onSelectMarker,
  weatherOverlay = null,
}: TacticalCoordinateMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [viewportWidth, setViewportWidth] = useState(840);
  const [zoomOffset, setZoomOffset] = useState(0);
  const [focusCoord, setFocusCoord] = useState<{ lat: number; lon: number } | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [internalSelected, setInternalSelected] = useState<MapMarker | null>(null);
  const [tileErrors, setTileErrors] = useState<Record<string, boolean>>({});
  const [dragOrigin, setDragOrigin] = useState<{ clientX: number; clientY: number; lat: number; lon: number } | null>(
    null
  );
  const [layers, setLayers] = useState({
    incident: true,
    ambulance: true,
    hospital: true,
    police: true,
    fuel: false,
    routes: true,
  });

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 120) {
          setViewportWidth(Math.round(entry.contentRect.width));
        }
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const activeSelectedId = selectedMarkerId || internalSelected?.id || null;

  useEffect(() => {
    if (selectedMarkerId) {
      const m = markers.find((x) => x.id === selectedMarkerId);
      if (m) setInternalSelected(m);
    }
  }, [selectedMarkerId, markers]);

  const validMarkers = useMemo(
    () =>
      markers.filter(
        (m) => hasValidCoords(m.latitude, m.longitude) && (!showLayerControls || layers[m.kind])
      ),
    [markers, showLayerControls, layers]
  );

  const visibleRoutes = useMemo(
    () => (showLayerControls && !layers.routes ? [] : routes),
    [routes, showLayerControls, layers.routes]
  );

  const incidentMarker = useMemo(
    () =>
      validMarkers.find((m) => m.kind === 'incident' && (m.selected || m.id === activeSelectedId)) ||
      validMarkers.find((m) => m.kind === 'incident') ||
      null,
    [validMarkers, activeSelectedId]
  );

  const selectedHospitalMarker = useMemo(
    () =>
      validMarkers.find(
        (m) => m.kind === 'hospital' && (m.selected || m.id === activeSelectedId || m.eligible)
      ) || null,
    [validMarkers, activeSelectedId]
  );

  // Frame fit-bounds tightly around active scene (prevent cross-state outliers from dwarfing city scale)
  const sceneCoords = useMemo(() => {
    const lats: number[] = [];
    const lons: number[] = [];
    const anchor = incidentMarker;
    for (const m of validMarkers) {
      const lat = m.latitude as number;
      const lon = m.longitude as number;
      if (
        anchor &&
        !m.selected &&
        m.id !== activeSelectedId &&
        (Math.abs(lat - (anchor.latitude as number)) > 0.35 ||
          Math.abs(lon - (anchor.longitude as number)) > 0.35)
      ) {
        continue;
      }
      lats.push(lat);
      lons.push(lon);
    }
    for (const r of visibleRoutes) {
      if (hasValidCoords(r.fromLat, r.fromLon)) {
        lats.push(r.fromLat);
        lons.push(r.fromLon);
      }
      if (hasValidCoords(r.toLat, r.toLon)) {
        lats.push(r.toLat);
        lons.push(r.toLon);
      }
      if (r.geometry?.coordinates) {
        for (const [lon, lat] of r.geometry.coordinates) {
          if (hasValidCoords(lat, lon)) {
            lats.push(lat);
            lons.push(lon);
          }
        }
      }
    }
    if (lats.length === 0) {
      for (const m of validMarkers) {
        lats.push(m.latitude as number);
        lons.push(m.longitude as number);
      }
    }
    return { lats, lons };
  }, [validMarkers, visibleRoutes, incidentMarker, activeSelectedId]);

  const { centerLat, centerLon, tileZ } = useMemo(() => {
    const { lats, lons } = sceneCoords;
    if (lats.length === 0 || lons.length === 0) {
      return { centerLat: 11.6643, centerLon: 78.146, tileZ: 14 };
    }
    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLon = Math.min(...lons);
    const maxLon = Math.max(...lons);

    const cLat = focusCoord ? focusCoord.lat : (minLat + maxLat) / 2;
    const cLon = focusCoord ? focusCoord.lon : (minLon + maxLon) / 2;

    // Fit bounding box into integer OSM zoom level 11..16
    const pMin = projectWorld(maxLat, minLon, 0);
    const pMax = projectWorld(minLat, maxLon, 0);
    const dx = Math.max(pMax.wx - pMin.wx, 0.0025);
    const dy = Math.max(pMax.wy - pMin.wy, 0.0025);
    const fitZx = Math.log2((viewportWidth * 0.72) / dx);
    const fitZy = Math.log2((height * 0.72) / dy);
    const baseZ = Math.max(11, Math.min(16, Math.floor(Math.min(fitZx, fitZy))));
    const z = Math.max(10, Math.min(17, baseZ + zoomOffset));
    return { centerLat: cLat, centerLon: cLon, tileZ: z };
  }, [sceneCoords, focusCoord, viewportWidth, height, zoomOffset]);

  const centerWorld = useMemo(
    () => projectWorld(centerLat, centerLon, tileZ),
    [centerLat, centerLon, tileZ]
  );

  const topLeftWx = centerWorld.wx - viewportWidth / 2;
  const topLeftWy = centerWorld.wy - height / 2;

  const project = (lat: number, lon: number): { x: number; y: number } => {
    const { wx, wy } = projectWorld(lat, lon, tileZ);
    return {
      x: wx - topLeftWx,
      y: wy - topLeftWy,
    };
  };

  // Compute visible OSM 256x256 tile grid
  const osmTiles = useMemo(() => {
    const maxTileIndex = Math.pow(2, tileZ) - 1;
    const startX = Math.floor(topLeftWx / TILE_SIZE);
    const endX = Math.floor((topLeftWx + viewportWidth) / TILE_SIZE);
    const startY = Math.floor(topLeftWy / TILE_SIZE);
    const endY = Math.floor((topLeftWy + height) / TILE_SIZE);
    const out: Array<{ key: string; url: string; left: number; top: number }> = [];
    for (let ty = startY; ty <= endY; ty++) {
      if (ty < 0 || ty > maxTileIndex) continue;
      for (let tx = startX; tx <= endX; tx++) {
        const wrappedX = ((tx % (maxTileIndex + 1)) + (maxTileIndex + 1)) % (maxTileIndex + 1);
        const key = `${tileZ}-${wrappedX}-${ty}`;
        out.push({
          key,
          url: `https://tile.openstreetmap.org/${tileZ}/${wrappedX}/${ty}.png`,
          left: tx * TILE_SIZE - topLeftWx,
          top: ty * TILE_SIZE - topLeftWy,
        });
      }
    }
    return out;
  }, [tileZ, topLeftWx, topLeftWy, viewportWidth, height]);

  // Cluster dense unverified hospitals when zoomed out (<15)
  const { singles, clusters } = useMemo(() => {
    const outSingles: Array<{ marker: MapMarker; x: number; y: number }> = [];
    const clusterPool: Array<{ marker: MapMarker; x: number; y: number }> = [];

    for (const m of validMarkers) {
      const { x, y } = project(m.latitude as number, m.longitude as number);
      if (x < -40 || x > viewportWidth + 40 || y < -40 || y > height + 40) {
        if (!m.selected && m.kind !== 'incident') continue;
      }
      const keepIndividual =
        tileZ >= 15 ||
        m.kind !== 'hospital' ||
        m.eligible === true ||
        m.selected === true ||
        m.id === activeSelectedId;
      if (keepIndividual) {
        outSingles.push({ marker: m, x, y });
      } else {
        clusterPool.push({ marker: m, x, y });
      }
    }

    const outClusters: ClusterNode[] = [];
    const gridPx = 36;
    const buckets = new Map<string, Array<{ marker: MapMarker; x: number; y: number }>>();
    for (const item of clusterPool) {
      const gx = Math.floor(item.x / gridPx);
      const gy = Math.floor(item.y / gridPx);
      const key = `${gx}:${gy}`;
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key)!.push(item);
    }

    buckets.forEach((list, key) => {
      if (list.length === 1) {
        outSingles.push(list[0]);
      } else {
        const avgX = list.reduce((s, v) => s + v.x, 0) / list.length;
        const avgY = list.reduce((s, v) => s + v.y, 0) / list.length;
        const avgLat = list.reduce((s, v) => s + (v.marker.latitude as number), 0) / list.length;
        const avgLon = list.reduce((s, v) => s + (v.marker.longitude as number), 0) / list.length;
        outClusters.push({
          id: `cluster-${key}`,
          x: avgX,
          y: avgY,
          lat: avgLat,
          lon: avgLon,
          items: list.map((l) => l.marker),
        });
      }
    });

    return { singles: outSingles, clusters: outClusters };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [validMarkers, tileZ, topLeftWx, topLeftWy, viewportWidth, height, activeSelectedId]);

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if ((e.target as HTMLElement).closest('[data-map-pin="true"]')) return;
    setDragOrigin({ clientX: e.clientX, clientY: e.clientY, lat: centerLat, lon: centerLon });
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragOrigin) return;
    const dx = e.clientX - dragOrigin.clientX;
    const dy = e.clientY - dragOrigin.clientY;
    const worldStart = projectWorld(dragOrigin.lat, dragOrigin.lon, tileZ);
    const scale = TILE_SIZE * Math.pow(2, tileZ);
    const newLon = ((worldStart.wx - dx) / scale) * 360 - 180;
    const n = Math.PI - (2 * Math.PI * (worldStart.wy - dy)) / scale;
    const newLat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
    setFocusCoord({ lat: newLat, lon: newLon });
  };

  const handlePointerUp = () => setDragOrigin(null);

  if (markers.filter((m) => hasValidCoords(m.latitude, m.longitude)).length === 0) {
    return (
      <div className="cc-card p-6">
        <h3 className="text-sm font-bold text-ops-text flex items-center gap-2 mb-3">
          <Compass className="h-4 w-4 text-[#168C83]" />
          {title}
        </h3>
        <div className="rounded-xl border border-dashed border-ops-border bg-ops-elevated/40 p-8 text-center">
          <Info className="h-6 w-6 text-ops-muted mx-auto mb-2" />
          <p className="text-sm font-semibold text-ops-text">Location Coordinates Unavailable</p>
          <p className="text-xs text-ops-muted mt-1 max-w-md mx-auto">
            No valid coordinates exist for this selection. CrashCare AI never fabricates GPS positions.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="cc-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h3 className="text-sm font-bold text-ops-text flex items-center gap-2">
            <Compass className="h-4 w-4 text-[#168C83]" />
            {title}
            <span className="rounded-md border border-ops-border bg-ops-elevated px-1.5 py-0.5 text-[10px] font-mono text-ops-muted">
              Z{tileZ} · OSM
            </span>
          </h3>
          <p className="text-[11px] text-ops-muted mt-0.5">{subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {showLayerControls && (
            <div className="flex flex-wrap items-center gap-1 mr-1">
              <Layers className="h-3.5 w-3.5 text-ops-muted mr-0.5 hidden sm:inline" aria-hidden="true" />
              {(['incident', 'ambulance', 'hospital', 'police', 'fuel', 'routes'] as const).map((key) => {
                const active = layers[key];
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
                    className={`rounded-lg border px-2 py-1 text-[11px] font-semibold capitalize transition-colors ${
                      active
                        ? 'bg-ops-elevated border-[#168C83]/50 text-ops-text'
                        : 'bg-ops-surface border-ops-border text-ops-muted'
                    }`}
                  >
                    {key}
                  </button>
                );
              })}
            </div>
          )}

          {incidentMarker && (
            <button
              type="button"
              onClick={() => {
                setFocusCoord({
                  lat: incidentMarker.latitude as number,
                  lon: incidentMarker.longitude as number,
                });
                setZoomOffset(1);
              }}
              className="rounded-lg border border-ops-border bg-ops-surface px-2 py-1 text-[11px] font-semibold text-ops-text hover:bg-ops-elevated inline-flex items-center gap-1"
              title="Zoom to Incident"
            >
              <Crosshair className="h-3.5 w-3.5 text-red-500" /> Incident
            </button>
          )}
          {selectedHospitalMarker && (
            <button
              type="button"
              onClick={() => {
                setFocusCoord({
                  lat: selectedHospitalMarker.latitude as number,
                  lon: selectedHospitalMarker.longitude as number,
                });
                setZoomOffset(1);
              }}
              className="rounded-lg border border-ops-border bg-ops-surface px-2 py-1 text-[11px] font-semibold text-ops-text hover:bg-ops-elevated inline-flex items-center gap-1"
              title="Zoom to Selected Hospital"
            >
              <Building2 className="h-3.5 w-3.5 text-[#168C83]" /> Hospital
            </button>
          )}

          <button
            type="button"
            onClick={() => setZoomOffset((z) => Math.min(z + 1, 3))}
            className="rounded-lg border border-ops-border bg-ops-surface p-1.5 text-ops-text hover:bg-ops-elevated"
            title="Zoom in"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoomOffset((z) => Math.max(z - 1, -3))}
            className="rounded-lg border border-ops-border bg-ops-surface p-1.5 text-ops-text hover:bg-ops-elevated"
            title="Zoom out"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setFocusCoord(null);
              setZoomOffset(0);
            }}
            className="rounded-lg border border-ops-border bg-ops-surface p-1.5 text-ops-text hover:bg-ops-elevated"
            title="Fit all bounds"
            aria-label="Fit map bounds"
          >
            <LocateFixed className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        style={{ height }}
        className="relative rounded-xl border border-ops-border bg-ops-elevated overflow-hidden select-none"
      >
        {/* Top-Left Weather Overlay Chip */}
        {weatherOverlay && (
          <div className="pointer-events-none absolute top-2.5 left-2.5 z-20 rounded-xl border border-ops-border bg-ops-surface/90 px-2.5 py-1.5 text-[11px] font-semibold text-ops-text shadow-lg backdrop-blur-sm flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                weatherOverlay.risk === 'HIGH'
                  ? 'bg-red-500'
                  : weatherOverlay.risk === 'ELEVATED'
                    ? 'bg-amber-400'
                    : 'bg-teal-400'
              }`}
            />
            <span>
              {weatherOverlay.tempC != null ? `${weatherOverlay.tempC.toFixed(1)}°C · ` : ''}
              {weatherOverlay.condition}
              {weatherOverlay.visibilityM != null ? ` · Vis ${(weatherOverlay.visibilityM / 1000).toFixed(1)}km` : ''}
            </span>
            <span className="rounded bg-ops-elevated px-1.5 py-0.5 text-[9px] font-bold uppercase text-ops-muted">
              {weatherOverlay.status}
            </span>
          </div>
        )}
        {/* Real OpenStreetMap Slippy Tile Layer */}
        <div className="cc-osm-tiles pointer-events-none absolute inset-0" aria-hidden="true">
          {osmTiles.map((t) =>
            tileErrors[t.key] ? null : (
              <img
                key={t.key}
                src={t.url}
                alt=""
                width={TILE_SIZE}
                height={TILE_SIZE}
                loading="lazy"
                onError={() => setTileErrors((prev) => ({ ...prev, [t.key]: true }))}
                style={{
                  position: 'absolute',
                  left: t.left,
                  top: t.top,
                  width: TILE_SIZE,
                  height: TILE_SIZE,
                  maxWidth: 'none',
                }}
              />
            )
          )}
        </div>

        {/* Fallback grid if OSM tile network unavailable */}
        <svg
          width={viewportWidth}
          height={height}
          viewBox={`0 0 ${viewportWidth} ${height}`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
          className="relative z-10 block w-full h-full cursor-grab active:cursor-grabbing"
        >
          {/* Active OSRM Routes + Midpoint ETA Badges */}
          {visibleRoutes.map((route) => {
            const hasGeom = route.geometry?.coordinates && route.geometry.coordinates.length >= 2;
            const pts = hasGeom
              ? route.geometry!.coordinates.map(([lon, lat]) => project(lat, lon))
              : [project(route.fromLat, route.fromLon), project(route.toLat, route.toLon)];
            const pointsStr = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
            const midPt = pts[Math.floor(pts.length / 2)] || pts[0];
            const strokeColor = route.tone === 'hospital' ? '#14B8A6' : '#3B82F6';
            const chipText =
              route.etaMin != null && route.distanceKm != null
                ? `${route.etaMin.toFixed(1)}m · ${route.distanceKm.toFixed(1)}km`
                : route.label;

            return (
              <g key={route.id}>
                {/* Crisp Halo under polyline for high contrast on both light/dark OSM */}
                <polyline
                  fill="none"
                  stroke="rgba(11,18,32,0.55)"
                  strokeWidth={hasGeom ? 6.5 : 4.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={pointsStr}
                />
                <polyline
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={hasGeom ? 3.5 : 2.5}
                  strokeDasharray={hasGeom ? undefined : '7 5'}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={pointsStr}
                />
                {midPt && midPt.x > 48 && midPt.x < viewportWidth - 80 && midPt.y > 24 && midPt.y < height - 24 && (
                  <g transform={`translate(${midPt.x}, ${midPt.y + 14})`}>
                    <rect
                      x={-48}
                      y={-11}
                      width={96}
                      height={19}
                      rx={9}
                      fill="#0F172A"
                      fillOpacity={0.92}
                      stroke={strokeColor}
                      strokeWidth={1.2}
                    />
                    <text
                      x={0}
                      y={2}
                      textAnchor="middle"
                      fontSize={9.5}
                      fontWeight={700}
                      fill="#F8FAFC"
                    >
                      {chipText}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {/* Hospital Clusters */}
          {clusters.map((cl) => (
            <g
              key={cl.id}
              data-map-pin="true"
              transform={`translate(${cl.x}, ${cl.y})`}
              onClick={() => {
                setFocusCoord({ lat: cl.lat, lon: cl.lon });
                setZoomOffset((z) => Math.min(z + 1, 3));
              }}
              onMouseEnter={() => setHoveredId(cl.id)}
              onMouseLeave={() => setHoveredId(null)}
              className="cursor-pointer"
            >
              <circle r={14} fill="#0F172A" fillOpacity={0.25} />
              <circle r={10.5} fill="#475569" stroke="#FFFFFF" strokeWidth={2} />
              <text x={0} y={3.5} textAnchor="middle" fontSize={10} fontWeight={700} fill="#FFFFFF">
                {cl.items.length}
              </text>
              {hoveredId === cl.id && (
                <g transform={`translate(${cl.x > viewportWidth - 180 ? -168 : 14}, -10)`}>
                  <rect width={154} height={20} rx={6} fill="#0F172A" fillOpacity={0.92} />
                  <text x={7} y={13.5} fontSize={10} fontWeight={600} fill="#F8FAFC">
                    {cl.items.length} facilities · click to expand
                  </text>
                </g>
              )}
            </g>
          ))}

          {/* Individual Markers (clamped edge-safe labels; pulse on critical incidents) */}
          {singles.map(({ marker, x, y }) => {
            const isSel = marker.selected || marker.id === activeSelectedId;
            const isHov = hoveredId === marker.id;
            const showLabel = marker.kind === 'incident' || isHov || (isSel && !incidentMarker);
            const isCritical = marker.label.toUpperCase().includes('CRITICAL') || marker.kind === 'incident';

            const fill =
              marker.kind === 'incident'
                ? '#EF4444'
                : marker.kind === 'ambulance'
                  ? marker.eligible === false
                    ? '#94A3B8'
                    : '#2563EB'
                  : marker.kind === 'police'
                    ? '#6366F1'
                    : marker.kind === 'fuel'
                      ? '#F59E0B'
                      : isSel || marker.eligible
                        ? '#14B8A6'
                        : '#94A3B8';

            const radius =
              marker.kind === 'incident'
                ? 8.5
                : marker.kind === 'police' || marker.kind === 'fuel'
                  ? 5.5
                  : isSel || marker.eligible
                    ? 7
                    : 5.5;
            const shortLabel = marker.label.length > 26 ? `${marker.label.slice(0, 26)}…` : marker.label;
            const pillW = Math.max(84, shortLabel.length * 6.1 + 14);
            const flipLeft = x + 12 + pillW > viewportWidth - 10;
            const labelOffsetX = flipLeft ? -12 - pillW : 12;
            const clampedDy = y < 34 ? 12 : -26;

            return (
              <g
                key={marker.id}
                data-map-pin="true"
                transform={`translate(${x}, ${y})`}
                onClick={() => {
                  setInternalSelected(marker);
                  onSelectMarker?.(marker);
                }}
                onMouseEnter={() => setHoveredId(marker.id)}
                onMouseLeave={() => setHoveredId(null)}
                className="cursor-pointer"
              >
                {marker.kind === 'incident' && isCritical && (
                  <circle r={13} fill="#EF4444" fillOpacity={0.35} className="cc-pulse-ring" />
                )}
                {isSel && <circle r={14} fill={fill} fillOpacity={0.22} />}
                <circle r={radius} fill={fill} stroke="#FFFFFF" strokeWidth={2.2} />
                {showLabel && (
                  <g transform={`translate(${labelOffsetX}, ${clampedDy})`}>
                    <rect
                      x={0}
                      y={0}
                      rx={6}
                      width={pillW}
                      height={20}
                      fill="#0F172A"
                      fillOpacity={0.93}
                      stroke={marker.kind === 'incident' ? '#EF4444' : isSel ? '#14B8A6' : '#334155'}
                      strokeWidth={1}
                    />
                    <text x={7} y={13.5} fontSize={10} fontWeight={600} fill="#F8FAFC">
                      {shortLabel}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>

        {/* OSM Attribution Pill */}
        <div className="pointer-events-none absolute bottom-2 right-2 z-20 rounded-md bg-black/70 px-2 py-0.5 text-[10px] font-medium text-slate-200">
          © OpenStreetMap contributors · Drag to pan
        </div>

        {/* Popup Detail Card */}
        {internalSelected && (
          <div className="absolute bottom-3 left-3 right-3 sm:right-auto sm:max-w-sm z-30 rounded-xl bg-ops-surface/95 border border-ops-border p-3 shadow-2xl backdrop-blur-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-ops-text">{internalSelected.label}</span>
              <button
                type="button"
                onClick={() => setInternalSelected(null)}
                className="text-[11px] font-semibold text-ops-muted hover:text-ops-text"
              >
                Close
              </button>
            </div>
            {internalSelected.subtitle && (
              <p className="text-[11px] text-ops-muted mt-0.5">{internalSelected.subtitle}</p>
            )}
            <p className="text-[11px] font-mono text-ops-muted mt-1">
              {(internalSelected.latitude as number).toFixed(5)},{' '}
              {(internalSelected.longitude as number).toFixed(5)}
              {internalSelected.isSimulation ? ' · SIMULATION' : ''}
            </p>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-ops-muted">
        <div className="flex flex-wrap items-center gap-3.5">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Incident
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-blue-600" /> Eligible Ambulance
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-teal-500" /> Verified Hospital
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-indigo-500" /> Police
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Fuel
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-400" /> Unverified OSM
          </span>
        </div>
        {visibleRoutes.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {visibleRoutes.map((r) => (
              <span
                key={r.id}
                className="rounded-md bg-ops-elevated border border-ops-border px-2.5 py-0.5 font-medium text-ops-text"
              >
                {r.label}: {r.distanceKm != null ? `${r.distanceKm.toFixed(2)} km` : 'N/A'} ·{' '}
                {r.etaMin != null ? `${r.etaMin.toFixed(1)} min` : 'N/A'} ({r.source},{' '}
                {r.isLiveTraffic ? 'live traffic' : 'no live traffic'})
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
