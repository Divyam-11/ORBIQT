"use client";

import { useMemo } from "react";
import { Cartesian3, Color, EllipsoidTerrainProvider, Ion, TileMapServiceImageryProvider } from "cesium";
import { CameraFlyTo, Entity, ImageryLayer, PointGraphics, PolylineGraphics, Viewer } from "resium";

import type { LinkBudgetConfig, PassMinute, WindowResult } from "@/lib/api/types";
import { passTrackSegments, windowTrackPoints } from "@/lib/simulator/derivations";

if (typeof window !== "undefined") {
  (window as typeof window & { CESIUM_BASE_URL?: string }).CESIUM_BASE_URL = "/cesium";
  Ion.defaultAccessToken = "";
}

function groundPoint(lat: number, lon: number, lift = 0) {
  return Cartesian3.fromDegrees(lon, lat, lift);
}

function segmentPositions(points: PassMinute[]) {
  return points.map((point) => groundPoint(point.sat_lat, point.sat_lon, 8000));
}

export default function CesiumPassPlaybackGlobe({ passData, config, currentIndex, selectedWindow, cameraKey }: { passData: PassMinute[]; config: LinkBudgetConfig; currentIndex: number; selectedWindow?: WindowResult; cameraKey: string }) {
  const baseLayer = useMemo(() => TileMapServiceImageryProvider.fromUrl("/cesium/Assets/Textures/NaturalEarthII"), []);
  const segments = useMemo(() => passTrackSegments(passData), [passData]);
  const selectedSegments = useMemo(() => passTrackSegments(windowTrackPoints(passData, selectedWindow)), [passData, selectedWindow]);
  const station = useMemo(() => groundPoint(config.lat, config.lon, Math.max(config.elevation_m, 0)), [config.elevation_m, config.lat, config.lon]);
  const current = passData[currentIndex];
  const currentPosition = current ? groundPoint(current.sat_lat, current.sat_lon, 14000) : undefined;
  const best = passData.find((point) => point.is_best_predicted);
  const bestPosition = best ? groundPoint(best.sat_lat, best.sat_lon, 12000) : undefined;
  const cameraTarget = current ? groundPoint(current.sat_lat, current.sat_lon, 19000000) : groundPoint(config.lat, config.lon, 19000000);

  return (
    <div className="cesium-viewer-frame simulator-cesium-frame">
      <Viewer full baseLayer={false} terrainProvider={new EllipsoidTerrainProvider()} animation={false} timeline={false} baseLayerPicker={false} geocoder={false} homeButton={false} sceneModePicker={false} navigationHelpButton={false} fullscreenButton={false} infoBox={false} selectionIndicator={false} shouldAnimate={false} scene3DOnly requestRenderMode={false} className="simulator-cesium-viewer">
        <ImageryLayer imageryProvider={baseLayer} />
        <CameraFlyTo key={cameraKey} destination={cameraTarget} duration={1.1} once cancelFlightOnUnmount />
        {segments.map((segment, index) => segment.length > 1 && <Entity id={`simulator-track-${index}`} key={`track-${index}`}><PolylineGraphics positions={segmentPositions(segment)} width={2.2} material={Color.ORANGE.withAlpha(0.58)} /></Entity>)}
        {selectedSegments.map((segment, index) => segment.length > 1 && <Entity id={`simulator-selected-track-${index}`} key={`selected-${index}`}><PolylineGraphics positions={segmentPositions(segment)} width={4} material={Color.ORANGE.withAlpha(0.92)} /></Entity>)}
        <Entity id="simulator-station" position={station}><PointGraphics pixelSize={10} color={Color.WHITE} outlineColor={Color.ORANGE} outlineWidth={3} disableDepthTestDistance={Number.POSITIVE_INFINITY} /></Entity>
        {bestPosition && <Entity id="simulator-best-minute" position={bestPosition}><PointGraphics pixelSize={9} color={Color.YELLOW} outlineColor={Color.WHITE} outlineWidth={2} disableDepthTestDistance={Number.POSITIVE_INFINITY} /></Entity>}
        {currentPosition && <Entity id="simulator-current-minute" position={currentPosition}><PointGraphics pixelSize={14} color={Color.LIME} outlineColor={Color.WHITE} outlineWidth={2} disableDepthTestDistance={Number.POSITIVE_INFINITY} /></Entity>}
      </Viewer>
    </div>
  );
}
