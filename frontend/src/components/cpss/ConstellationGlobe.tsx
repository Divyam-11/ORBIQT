"use client";

import { useMemo } from "react";
import { Cartesian3, Color, EllipsoidTerrainProvider, Ion, TileMapServiceImageryProvider } from "cesium";
import { Entity, ImageryLayer, LabelGraphics, PointGraphics, PolylineGraphics, Viewer } from "resium";

import { decisionState, type FrameSatellite, type Link, type Station } from "@/lib/cpss/types";

if (typeof window !== "undefined") {
  (window as typeof window & { CESIUM_BASE_URL?: string }).CESIUM_BASE_URL = "/cesium";
  Ion.defaultAccessToken = "";
}

/** Decision-state colours, matched to the page legend. */
const STATE_COLOR: Record<string, Color> = {
  transmitting: Color.fromCssColorString("#f2791b"),
  leader: Color.fromCssColorString("#ffd479"),
  sensing: Color.fromCssColorString("#65d692"),
  contact: Color.fromCssColorString("#7cc7ff"),
  idle: Color.fromCssColorString("#8d8f8a"),
  dead: Color.fromCssColorString("#5a3a3a"),
};

function position(latitude: number, longitude: number, altitudeKm: number) {
  return Cartesian3.fromDegrees(longitude, latitude, altitudeKm * 1000);
}

export default function ConstellationGlobe({
  satellites,
  links,
  stations,
  selectedNoradId,
  onSelect,
}: {
  satellites: FrameSatellite[];
  links: Link[];
  /** The whole ground segment. A satellite downlinks to whichever site is
   *  best placed for it, so the beam has to know which one that was. */
  stations: Station[];
  selectedNoradId: number | null;
  onSelect: (noradId: number) => void;
}) {
  const baseLayer = useMemo(
    () => TileMapServiceImageryProvider.fromUrl("/cesium/Assets/Textures/NaturalEarthII"),
    [],
  );
  const terrainProvider = useMemo(() => new EllipsoidTerrainProvider(), []);
  const stationPositions = useMemo(
    () =>
      stations.map((entry) =>
        Cartesian3.fromDegrees(entry.lon, entry.lat, Math.max(entry.elevation_m, 0)),
      ),
    [stations],
  );

  return (
    <div className="cesium-viewer-frame cpss-cesium-frame">
      <Viewer
        full
        baseLayer={false}
        terrainProvider={terrainProvider}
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
        className="cpss-cesium-viewer"
      >
        <ImageryLayer imageryProvider={baseLayer} />

        {stationPositions.map((stationPosition, index) => (
          <Entity id={`cpss-station-${index}`} key={`station-${index}`} position={stationPosition}>
            <PointGraphics
              pixelSize={11}
              color={Color.WHITE}
              outlineColor={STATE_COLOR.transmitting}
              outlineWidth={3}
              disableDepthTestDistance={Number.POSITIVE_INFINITY}
            />
            <LabelGraphics
              text={stations[index]?.name ?? "Ground station"}
              font="500 12px Poppins, sans-serif"
              fillColor={Color.WHITE}
              showBackground
              backgroundColor={Color.fromCssColorString("rgba(10,11,10,0.72)")}
              pixelOffset={new Cartesian3(0, -22, 0)}
              disableDepthTestDistance={Number.POSITIVE_INFINITY}
            />
          </Entity>
        ))}

        {/* Inter-satellite links currently inside the coordination range. */}
        {links.map((link) => {
          const source = satellites[link.source];
          const target = satellites[link.target];
          if (!source || !target) return null;
          return (
            <Entity id={`cpss-link-${link.source}-${link.target}`} key={`link-${link.source}-${link.target}`}>
              <PolylineGraphics
                positions={[
                  position(source.lat, source.lon, source.altitude_km),
                  position(target.lat, target.lon, target.altitude_km),
                ]}
                width={1.1}
                material={Color.fromCssColorString("#65d692").withAlpha(0.28)}
              />
            </Entity>
          );
        })}

        {/* Downlink beams, drawn to the station each satellite actually used. */}
        {satellites
          .filter((satellite) => satellite.transmitting)
          .map((satellite) => {
            const target = stationPositions[satellite.station_index ?? 0] ?? stationPositions[0];
            if (!target) return null;
            return (
              <Entity id={`cpss-downlink-${satellite.norad_id}`} key={`downlink-${satellite.norad_id}`}>
                <PolylineGraphics
                  positions={[
                    position(satellite.lat, satellite.lon, satellite.altitude_km),
                    target,
                  ]}
                  width={2.6}
                  material={STATE_COLOR.transmitting.withAlpha(0.85)}
                />
              </Entity>
            );
          })}

        {satellites.map((satellite) => {
          const state = decisionState(satellite);
          const selected = satellite.norad_id === selectedNoradId;
          return (
            <Entity
              id={`cpss-sat-${satellite.norad_id}`}
              key={satellite.norad_id}
              position={position(satellite.lat, satellite.lon, satellite.altitude_km)}
              onClick={() => onSelect(satellite.norad_id)}
            >
              <PointGraphics
                pixelSize={selected ? 16 : satellite.transmitting ? 13 : 10}
                color={STATE_COLOR[state] ?? STATE_COLOR.idle}
                outlineColor={selected ? Color.WHITE : Color.fromCssColorString("rgba(255,255,255,0.45)")}
                outlineWidth={selected ? 3 : 1.4}
                disableDepthTestDistance={Number.POSITIVE_INFINITY}
              />
              {selected && (
                <LabelGraphics
                  text={satellite.name}
                  font="600 12px Poppins, sans-serif"
                  fillColor={Color.WHITE}
                  showBackground
                  backgroundColor={Color.fromCssColorString("rgba(10,11,10,0.78)")}
                  pixelOffset={new Cartesian3(0, -24, 0)}
                  disableDepthTestDistance={Number.POSITIVE_INFINITY}
                />
              )}
            </Entity>
          );
        })}
      </Viewer>
    </div>
  );
}
