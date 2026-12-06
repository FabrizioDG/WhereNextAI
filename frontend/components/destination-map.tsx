"use client";

import { useEffect, useRef, useState } from "react";
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
} from "maplibre-gl";

import "maplibre-gl/dist/maplibre-gl.css";

export interface MapPoint {
  id: string;
  name: string;
  country: string;
  lat: number;
  lon: number;
  price: number | null;
  score: number | null;
}

const ATTRIBUTION =
  '<a href="https://demotiles.maplibre.org/" target="_blank" rel="noreferrer">MapLibre demo tiles</a> · Natural Earth';

function popupContent(point: MapPoint): HTMLElement {
  const root = document.createElement("div");
  root.className = "text-xs text-stone-900";
  const title = document.createElement("p");
  title.className = "font-semibold";
  title.textContent = point.name;
  const details = document.createElement("p");
  details.textContent = [
    point.country,
    point.price !== null ? `€${Math.round(point.price)} pp` : "fare unknown",
    point.score !== null ? `score ${point.score}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  root.append(title, details);
  return root;
}

export function DestinationMap({ points }: { points: MapPoint[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markersRef = useRef<Marker[]>([]);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) {
      return;
    }
    setWorkerUrl("/maplibre-gl-worker.mjs");
    const map = new MapLibreMap({
      container: containerRef.current,
      style: "https://demotiles.maplibre.org/style.json",
      center: [10, 45],
      zoom: 3,
      attributionControl: false,
    });
    map.addControl(
      new AttributionControl({ compact: true, customAttribution: ATTRIBUTION }),
    );
    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    map.on("load", () => setReady(true));
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) {
      return;
    }
    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current = [];
    if (points.length === 0) {
      return;
    }

    const bounds = new LngLatBounds();
    for (const point of points) {
      const popup = new Popup({ offset: 24, closeButton: false }).setDOMContent(
        popupContent(point),
      );
      const marker = new Marker({ color: "#34d399" })
        .setLngLat([point.lon, point.lat])
        .setPopup(popup)
        .addTo(map);
      markersRef.current.push(marker);
      bounds.extend([point.lon, point.lat]);
    }

    if (points.length === 1) {
      map.easeTo({ center: [points[0].lon, points[0].lat], zoom: 6 });
    } else {
      map.fitBounds(bounds, { padding: 48, maxZoom: 6, duration: 0 });
    }
  }, [points, ready]);

  return (
    <div
      ref={containerRef}
      role="region"
      aria-label="Map of candidate destinations"
      className="h-full min-h-[320px] w-full"
    />
  );
}
