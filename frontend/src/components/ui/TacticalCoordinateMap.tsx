'use client';

import React, { useEffect, useMemo, useState } from 'react';
import {
  Building2,
  Compass,
  Crosshair,
  Info,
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
  kind: 'incident' | 'ambulance' | 'hospital';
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

interface TacticalCoordinateMapProps {
  markers: MapMarker[];
  routes?: MapRouteOverlay[];
  height?: number;
  title?: string;
  subtitle?: string;
  showLayerControls?: boolean;
  selectedMarkerId?: string | null;
  onSelectMarker?: (marker: MapMarker) => void;
}

interface ClusterNode {
  id: string;
  x: number;
  y: number;
  lat: number;
  lon: number;
  items: MapMarker[];
}

export function TacticalCoordinateMap({
  markers,
  routes = [],
  height = 360,
  title = 'Spatial Operations & Route Overlay',
  subtitle = 'Clustered map view with hover/click labels and OSRM road geometry (no live traffic).',
  showLayerControls = false,
  selectedMarkerId = null,
  onSelectMarker,
}: TacticalCoordinateMapProps) {
  const [zoom, setZoom] = useState(1);
  const [focusCoord, setFocusCoord] = useState<{ lat: number; lon: number } | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [internalSelected, setInternalSelected] = useState<MapMarker | null>(null);
  const [layers, setLayers] = useState({
    incident: true,
    ambulance: true,
    hospital: true,
    routes: true,
  });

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
    () => validMarkers.find((m) => m.kind === 'incident') || null,
    [validMarkers]
  );
  const selectedHospitalMarker = useMemo(
    () =>
      validMarkers.find(
        (m) => m.kind === 'hospital' && (m.selected || m.id === activeSelectedId || m.eligible)
      ) || null,
    [validMarkers, activeSelectedId]
  );

  const bounds = useMemo(() => {
    const lats: number[] = [];
    const lons: number[] = [];
    for (const m of validMarkers) {
      lats.push(m.latitude as number);
      lons.push(m.longitude as number);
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
    if (lats.length === 0 || lons.length === 0) return null;

    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLon = Math.min(...lons);
    const maxLon = Math.max(...lons);
    const latSpan = Math.max(maxLat - minLat, 0.015);
    const lonSpan = Math.max(maxLon - minLon, 0.015);
    const padLat = latSpan * 0.2;
    const padLon = lonSpan * 0.2;
    const centerLat = focusCoord ? focusCoord.lat : (minLat + maxLat) / 2;
    const centerLon = focusCoord ? focusCoord.lon : (minLon + maxLon) / 2;
    const halfLat = (latSpan / 2 + padLat) / zoom;
    const halfLon = (lonSpan / 2 + padLon) / zoom;

    return {
      minLat: centerLat - halfLat,
      maxLat: centerLat + halfLat,
      minLon: centerLon - halfLon,
      maxLon: centerLon + halfLon,
    };
  }, [validMarkers, visibleRoutes, zoom, focusCoord]);

  const project = (lat: number, lon: number): { x: number; y: number } => {
    if (!bounds) return { x: 400, y: 170 };
    const w = 800;
    const h = 340;
    const x = ((lon - bounds.minLon) / Math.max(bounds.maxLon - bounds.minLon, 1e-6)) * (w - 90) + 45;
    const y =
      h - 42 - ((lat - bounds.minLat) / Math.max(bounds.maxLat - bounds.minLat, 1e-6)) * (h - 84);
    return { x, y };
  };

  // Marker clustering for unverified/background hospitals when zoomed out (zoom < 1.6)
  const { singles, clusters } = useMemo(() => {
    const outSingles: Array<{ marker: MapMarker; x: number; y: number }> = [];
    const clusterPool: Array<{ marker: MapMarker; x: number; y: number }> = [];

    for (const m of validMarkers) {
      const { x, y } = project(m.latitude as number, m.longitude as number);
      const keepIndividual =
        zoom >= 1.6 ||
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
    const gridPx = 38;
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
  }, [validMarkers, bounds, zoom, activeSelectedId]);

  if (markers.filter((m) => hasValidCoords(m.latitude, m.longitude)).length === 0) {
    return (
      <div className="cc-card p-6">
        <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2 mb-3">
          <Compass className="h-4 w-4 text-teal-700" />
          {title}
        </h3>
        <div className="rounded-xl border border-dashed border-powder-blue bg-light-powder/45 p-8 text-center">
          <Info className="h-6 w-6 text-charcoal/55 mx-auto mb-2" />
          <p className="text-sm font-semibold text-deep-navy">Location Coordinates Unavailable</p>
          <p className="text-xs text-charcoal/70 mt-1 max-w-md mx-auto">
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
          <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
            <Compass className="h-4 w-4 text-teal-700" />
            {title}
          </h3>
          <p className="text-[11px] text-charcoal/70 mt-0.5">{subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {showLayerControls && (
            <div className="flex items-center gap-1 mr-1">
              {(['incident', 'ambulance', 'hospital', 'routes'] as const).map((key) => {
                const active = layers[key];
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
                    className={`rounded-lg border px-2 py-1 text-[11px] font-semibold capitalize transition-colors ${
                      active
                        ? 'bg-light-powder border-powder-blue text-deep-navy'
                        : 'bg-white border-slate-200 text-charcoal/55'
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
                setZoom(2.2);
              }}
              className="rounded-lg border border-[#DCEAF1] bg-white px-2 py-1 text-[11px] font-semibold text-deep-navy hover:bg-light-powder inline-flex items-center gap-1"
              title="Zoom to Incident"
            >
              <Crosshair className="h-3.5 w-3.5 text-red-600" /> Incident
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
                setZoom(2.2);
              }}
              className="rounded-lg border border-[#DCEAF1] bg-white px-2 py-1 text-[11px] font-semibold text-deep-navy hover:bg-light-powder inline-flex items-center gap-1"
              title="Zoom to Selected Hospital"
            >
              <Building2 className="h-3.5 w-3.5 text-teal-700" /> Hospital
            </button>
          )}

          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(z * 1.4, 4.5))}
            className="rounded-lg border border-[#DCEAF1] bg-white p-1.5 text-deep-navy hover:bg-light-powder"
            title="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(z / 1.4, 0.7))}
            className="rounded-lg border border-[#DCEAF1] bg-white p-1.5 text-deep-navy hover:bg-light-powder"
            title="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setFocusCoord(null);
              setZoom(1);
            }}
            className="rounded-lg border border-[#DCEAF1] bg-white p-1.5 text-deep-navy hover:bg-light-powder"
            title="Fit all bounds"
          >
            <LocateFixed className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="relative rounded-xl border border-[#DCEAF1] bg-[#F5FAFD] overflow-hidden">
        <svg viewBox="0 0 800 340" style={{ height }} className="w-full block select-none">
          {[1, 2, 3, 4, 5].map((idx) => (
            <React.Fragment key={idx}>
              <line
                x1={0}
                y1={(340 / 6) * idx}
                x2={800}
                y2={(340 / 6) * idx}
                stroke="#DFECF3"
                strokeDasharray="4 4"
              />
              <line
                x1={(800 / 6) * idx}
                y1={0}
                x2={(800 / 6) * idx}
                y2={340}
                stroke="#DFECF3"
                strokeDasharray="4 4"
              />
            </React.Fragment>
          ))}

          {/* Route Overlays */}
          {visibleRoutes.map((route) => {
            const hasGeom = route.geometry?.coordinates && route.geometry.coordinates.length >= 2;
            const pointsStr = hasGeom
              ? route.geometry!.coordinates
                  .map(([lon, lat]) => {
                    const pt = project(lat, lon);
                    return `${pt.x},${pt.y}`;
                  })
                  .join(' ')
              : (() => {
                  const p1 = project(route.fromLat, route.fromLon);
                  const p2 = project(route.toLat, route.toLon);
                  return `${p1.x},${p1.y} ${p2.x},${p2.y}`;
                })();
            const strokeColor = route.tone === 'hospital' ? '#0D9488' : '#1B3A52';
            return (
              <polyline
                key={route.id}
                fill="none"
                stroke={strokeColor}
                strokeWidth={hasGeom ? 3.5 : 2.2}
                strokeDasharray={hasGeom ? undefined : '6 4'}
                strokeOpacity={0.9}
                points={pointsStr}
              />
            );
          })}

          {/* Clusters */}
          {clusters.map((cl) => (
            <g
              key={cl.id}
              transform={`translate(${cl.x}, ${cl.y})`}
              onClick={() => {
                setFocusCoord({ lat: cl.lat, lon: cl.lon });
                setZoom((z) => Math.min(z * 1.9, 4));
              }}
              onMouseEnter={() => setHoveredId(cl.id)}
              onMouseLeave={() => setHoveredId(null)}
              className="cursor-pointer"
            >
              <circle r={12} fill="#1B3A52" fillOpacity={0.14} />
              <circle r={9.5} fill="#64748B" stroke="#FFFFFF" strokeWidth={2} />
              <text
                x={0}
                y={3.5}
                textAnchor="middle"
                fontSize={9.5}
                fontWeight={700}
                fill="#FFFFFF"
              >
                {cl.items.length}
              </text>
              {hoveredId === cl.id && (
                <text x={14} y={4} fontSize={10.5} fontWeight={600} fill="#1B3A52">
                  {cl.items.length} OSM facilities (click to expand)
                </text>
              )}
            </g>
          ))}

          {/* Individual Markers — Label shown ONLY on Incident, Selected, or Hovered */}
          {singles.map(({ marker, x, y }) => {
            const isSel = marker.selected || marker.id === activeSelectedId;
            const isHov = hoveredId === marker.id;
            const showLabel = marker.kind === 'incident' || isSel || isHov;

            const fill =
              marker.kind === 'incident'
                ? '#DC2626'
                : marker.kind === 'ambulance'
                  ? marker.eligible === false
                    ? '#94A3B8'
                    : '#1B3A52'
                  : isSel || marker.eligible
                    ? '#0D9488'
                    : '#94A3B8';

            const radius = marker.kind === 'incident' ? 7.5 : isSel || marker.eligible ? 6.5 : 5;

            return (
              <g
                key={marker.id}
                transform={`translate(${x}, ${y})`}
                onClick={() => {
                  setInternalSelected(marker);
                  onSelectMarker?.(marker);
                }}
                onMouseEnter={() => setHoveredId(marker.id)}
                onMouseLeave={() => setHoveredId(null)}
                className="cursor-pointer"
              >
                {(marker.kind === 'incident' || isSel) && (
                  <circle r={14} fill={fill} fillOpacity={0.18} />
                )}
                <circle r={radius} fill={fill} stroke="#FFFFFF" strokeWidth={2} />
                {showLabel && (
                  <g transform="translate(10, -8)">
                    <rect
                      x={0}
                      y={-3}
                      rx={5}
                      width={Math.min(marker.label.length, 28) * 6.2 + 12}
                      height={18}
                      fill="#1B3A52"
                      fillOpacity={0.92}
                    />
                    <text x={6} y={9.5} fontSize={10} fontWeight={600} fill="#FFFFFF">
                      {marker.label.length > 28 ? `${marker.label.slice(0, 28)}…` : marker.label}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>

        {internalSelected && (
          <div className="absolute bottom-3 left-3 right-3 sm:right-auto sm:max-w-sm rounded-xl bg-white/95 border border-powder-blue p-3 shadow-card-hover">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-deep-navy">{internalSelected.label}</span>
              <button
                type="button"
                onClick={() => setInternalSelected(null)}
                className="text-[11px] font-semibold text-charcoal/70 hover:text-deep-navy"
              >
                Close
              </button>
            </div>
            {internalSelected.subtitle && (
              <p className="text-[11px] text-charcoal/80 mt-0.5">{internalSelected.subtitle}</p>
            )}
            <p className="text-[11px] font-mono text-charcoal/70 mt-1">
              {(internalSelected.latitude as number).toFixed(5)},{' '}
              {(internalSelected.longitude as number).toFixed(5)}
              {internalSelected.isSimulation ? ' · SIMULATION' : ''}
            </p>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-charcoal/80">
        <div className="flex flex-wrap items-center gap-3.5">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-red-600" /> Incident
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-deep-navy" /> Eligible Ambulance
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-teal-600" /> Verified / Selected Hospital
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-400" /> Unverified OSM / Cluster
          </span>
        </div>
        {visibleRoutes.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {visibleRoutes.map((r) => (
              <span
                key={r.id}
                className="rounded-md bg-light-powder px-2.5 py-0.5 font-medium text-deep-navy"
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
