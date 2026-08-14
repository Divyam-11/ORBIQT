"use client";

import { useEffect, useMemo } from "react";
import { Cartesian3, Color, EllipsoidTerrainProvider, Ion, TileMapServiceImageryProvider } from "cesium";
import { CameraFlyTo, Entity, ImageryLayer, PointGraphics, PolylineGraphics, Viewer } from "resium";

import type { LinkBudgetConfig, LiveOrbitResponse } from "@/lib/api/types";

if (typeof window !== "undefined") {
  (window as typeof window & { CESIUM_BASE_URL?: string }).CESIUM_BASE_URL = "/cesium";
  Ion.defaultAccessToken = "";
}

function toCartesian(lat: number, lng: number, altitudeKm: number) {
  return Cartesian3.fromDegrees(lng, lat, Math.max(0, altitudeKm) * 1000);
}

export default function CesiumOrbitGlobe({
  data,
  config,
  cameraKey,
}: {
  data?: LiveOrbitResponse;
  config: LinkBudgetConfig;
  cameraKey: string;
}) {
  const baseLayer = useMemo(() => TileMapServiceImageryProvider.fromUrl("/cesium/Assets/Textures/NaturalEarthII"), []);
  const stationPosition = useMemo(() => toCartesian(config.lat, config.lon, Math.max(config.elevation_m / 1000, 0)), [config.elevation_m, config.lat, config.lon]);
  const trajectory = useMemo(() => data?.trajectory.map((point) => toCartesian(point.lat, point.lng, point.alt)) ?? [], [data?.trajectory]);
  const satellitePosition = data ? toCartesian(data.current_position.lat, data.current_position.lng, data.current_position.alt) : undefined;
  const lineOfSight = satellitePosition && data && data.current_position.elevation_deg > 0 ? [stationPosition, satellitePosition] : [];
  const cameraPosition = data ? toCartesian(data.current_position.lat, data.current_position.lng, Math.max(data.current_position.alt * 3.4, 1600)) : undefined;

  useEffect(() => {
    // Cesium's default credit is intentionally retained for the local Natural Earth imagery.
    document.documentElement.dataset.cesiumReady = "true";
    return () => {
      delete document.documentElement.dataset.cesiumReady;
    };
  }, []);

  return (
    <div className="cesium-viewer-frame">
      <Viewer
        full
        baseLayer={false}
        terrainProvider={new EllipsoidTerrainProvider()}
        animation={false}
        timeline={false}
        baseLayerPicker={false}
        geocoder={false}
        homeButton={false}
        sceneModePicker={false}
        navigationHelpButton={false}
        fullscreenButton={false}
        infoBox={false}
        selectionIndicator={false}
        shouldAnimate={false}
        scene3DOnly
        requestRenderMode={false}
        className="tracker-cesium-viewer"
      >
        <ImageryLayer imageryProvider={baseLayer} />
        {cameraPosition && <CameraFlyTo key={cameraKey} destination={cameraPosition} duration={1.15} once cancelFlightOnUnmount />}
        {trajectory.length > 1 && (
          <Entity id="tracker-trajectory">
            <PolylineGraphics positions={trajectory} width={2.2} material={Color.ORANGE.withAlpha(0.72)} />
          </Entity>
        )}
        <Entity id="tracker-ground-station" position={stationPosition}>
          <PointGraphics pixelSize={10} color={Color.WHITE} outlineColor={Color.ORANGE} outlineWidth={3} disableDepthTestDistance={Number.POSITIVE_INFINITY} />
        </Entity>
        {satellitePosition && (
          <Entity id="tracker-satellite" position={satellitePosition}>
            <PointGraphics pixelSize={13} color={Color.ORANGE} outlineColor={Color.WHITE} outlineWidth={2} disableDepthTestDistance={Number.POSITIVE_INFINITY} />
          </Entity>
        )}
        {lineOfSight.length === 2 && (
          <Entity id="tracker-line-of-sight">
            <PolylineGraphics positions={lineOfSight} width={2} material={Color.LIME.withAlpha(0.78)} depthFailMaterial={Color.LIME.withAlpha(0.35)} />
          </Entity>
        )}
      </Viewer>
    </div>
  );
}
