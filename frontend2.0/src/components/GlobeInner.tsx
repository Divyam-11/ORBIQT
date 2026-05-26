"use client";
import 'cesium/Build/Cesium/Widgets/widgets.css';
import React, { useEffect, useState, useRef, useMemo } from 'react';

// Next.js and Cesium setup.
// We must set the base URL before importing Resium/Cesium

let Cesium: any;
let Resium: any;

export default function GlobeInner({ config, onData }: { config?: any, onData?: (data: any) => void }) {
  const [isCesiumLoaded, setIsCesiumLoaded] = useState(false);
  const [orbitData, setOrbitData] = useState<any>(null);
  const viewerRef = useRef<any>(null);

  // Default fallback if no config provided
  const safeConfig = config || {
    satellite_name: "SENTINEL-1A",
    lat: 30.3398,
    lon: 76.3869,
    elevation_m: 250.0,
    freq_ghz: 12.0
  };

  useEffect(() => {
    // Dynamic import to avoid SSR issues
    Promise.all([
      import('cesium'),
      import('resium')
    ]).then(([cesium, resium]) => {
      Cesium = cesium;
      Resium = resium;
      
      // Set Cesium Base URL
      (window as any).CESIUM_BASE_URL = '/cesium';
      
      setIsCesiumLoaded(true);
    });
  }, []);

  useEffect(() => {
    let isMounted = true;
    let hasFlown = false;
    
    const fetchOrbit = () => {
      fetch('http://localhost:8000/live-orbit', {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(safeConfig)
      })
        .then(r => r.json())
        .then(d => {
          if (!isMounted) return;
          setOrbitData(d);
          if (onData) onData(d);
          
          // Only flyTo on the first fetch (when there is no orbitData yet) or if satellite changed
          if (viewerRef.current && viewerRef.current.cesiumElement && d.current_position && !hasFlown) {
            hasFlown = true;
            const viewer = viewerRef.current.cesiumElement;
            viewer.camera.flyTo({
              destination: Cesium.Cartesian3.fromDegrees(
                d.current_position.lng, 
                d.current_position.lat, 
                15000000
              ),
              duration: 2.0
            });
          }
        })
        .catch(e => console.error("Globe fetch error", e));
    };

    fetchOrbit(); // initial fetch
    const interval = setInterval(fetchOrbit, 5000); // Poll every 5s

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [JSON.stringify(config)]);

  // Initialize Google Photorealistic 3D Tiles with Vector Borders
  useEffect(() => {
    if (!isCesiumLoaded) return;
    let isMounted = true;
    if (viewerRef.current && viewerRef.current.cesiumElement) {
      const viewer = viewerRef.current.cesiumElement;
      
      const initLayers = async () => {
        try {
          viewer.scene.globe.show = false;
          const tileset = await Cesium.createGooglePhotorealistic3DTileset();
          
          if (isMounted) {
            viewer.scene.primitives.add(tileset);

            const borders = await Cesium.GeoJsonDataSource.load(
              'https://raw.githubusercontent.com/johan/world.geo.json/master/countries.geo.json',
              {
                stroke: Cesium.Color.fromCssColorString('#ffffff').withAlpha(0.4),
                strokeWidth: 2,
                fill: Cesium.Color.TRANSPARENT,
                clampToGround: true
              }
            );
            
            viewer.dataSources.add(borders);
          }
        } catch (error) {
          console.error(`Error loading tileset or vectors: ${error}`);
        }
      };
      
      initLayers();
    }
    return () => { isMounted = false; };
  }, [isCesiumLoaded]);

  if (!isCesiumLoaded) return <div className="w-full h-full flex items-center justify-center bg-black/50 text-white font-label-mono">INITIALIZING ENGINE...</div>;

  const { Viewer, Entity, PointGraphics, PolylineGraphics } = Resium;

  // Convert trajectory to Cartesian3 array for Polyline
  let trajectoryPositions = [];
  if (orbitData && orbitData.trajectory && orbitData.trajectory.length > 0) {
    trajectoryPositions = Cesium.Cartesian3.fromDegreesArrayHeights(
      orbitData.trajectory.flatMap((pt: any) => [pt.lng, pt.lat, (pt.alt || 500) * 1000])
    );
  }

  return (
    <div className="w-full h-full relative">
      <Viewer
        ref={viewerRef}
        timeline={false}
        animation={false}
        baseLayerPicker={false}
        navigationHelpButton={false}
        homeButton={false}
        geocoder={false}
        sceneModePicker={false}
        infoBox={false}
        selectionIndicator={false}
        fullscreenButton={false}
        requestRenderMode={true}
        maximumRenderTimeChange={Infinity}
        style={{ width: '100%', height: '100%' }}
      >
        {/* Render Trajectory Polyline */}
        {trajectoryPositions.length > 0 && (
          <Entity>
            <PolylineGraphics
              positions={trajectoryPositions}
              width={3}
              material={Cesium.Color.CYAN.withAlpha(0.8)}
            />
          </Entity>
        )}

        {/* Render Current Satellite Position */}
        {orbitData && orbitData.current_position && (
          <Entity
            position={Cesium.Cartesian3.fromDegrees(
              orbitData.current_position.lng,
              orbitData.current_position.lat,
              (orbitData.current_position.alt || 500) * 1000
            )}
            name={safeConfig.satellite_name}
            description="Live Telemetry Position"
          >
            <PointGraphics pixelSize={12} color={Cesium.Color.CYAN} outlineColor={Cesium.Color.WHITE} outlineWidth={2} />
          </Entity>
        )}
      </Viewer>

      {!orbitData && (
        <div className="absolute inset-0 flex flex-col items-center justify-center bg-[var(--color-surface)]/80 z-10 rounded-2xl backdrop-blur-sm pointer-events-none">
          <div className="w-8 h-8 border-4 border-primary border-t-transparent rounded-full animate-spin mb-4"></div>
          <p className="text-primary font-label-mono animate-pulse text-sm">Calculating Live Trajectory Subpoints...</p>
        </div>
      )}
    </div>
  );
}
