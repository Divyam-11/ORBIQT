"use client";
import React, { useEffect, useState, useRef, useMemo, useCallback } from 'react';
import Globe from 'react-globe.gl';

export default function GlobeInner() {
  const [orbitData, setOrbitData] = useState<any>(null);
  const globeRef = useRef<any>(null);

  useEffect(() => {
    fetch('http://localhost:8000/live-orbit')
      .then(r => r.json())
      .then(d => {
        setOrbitData(d);
        if (globeRef.current && d.current_position) {
          globeRef.current.pointOfView({ lat: d.current_position.lat, lng: d.current_position.lng, altitude: 2.5 }, 2000);
        }
      })
      .catch(e => console.error("Globe fetch error", e));
  }, []);

  const paths = useMemo(() => orbitData && orbitData.trajectory ? [{
    coords: orbitData.trajectory.map((p: any) => [p.lat, p.lng, p.alt])
  }] : [], [orbitData]);

  const points = useMemo(() => orbitData && orbitData.current_position ? [{
    lat: orbitData.current_position.lat,
    lng: orbitData.current_position.lng,
    size: 0.15,
    color: 'red',
    label: orbitData.satellite
  }] : [], [orbitData]);

  const pathPointLat = useCallback((p: any) => p[0], []);
  const pathPointLng = useCallback((p: any) => p[1], []);
  const pathPointAlt = useCallback((p: any) => 0.05, []);
  // Use hex instead of var(--color-primary) to prevent THREE.Color crash
  const pathColor = useCallback(() => '#22d3ee', []);

  return (
    <div className="w-full h-full relative z-0 flex items-center justify-center rounded-2xl overflow-hidden min-h-[500px]">
      <Globe
        ref={globeRef}
        globeImageUrl="//unpkg.com/three-globe/example/img/earth-blue-marble.jpg"
        bumpImageUrl="//unpkg.com/three-globe/example/img/earth-topology.png"
        backgroundImageUrl="//unpkg.com/three-globe/example/img/night-sky.png"
        
        pathsData={paths}
        pathPoints="coords"
        pathPointLat={pathPointLat}
        pathPointLng={pathPointLng}
        pathPointAlt={pathPointAlt}
        pathColor={pathColor}
        pathDashLength={0.1}
        pathDashGap={0.05}
        pathDashAnimateTime={20000}
        
        pointsData={points}
        pointColor="color"
        pointAltitude={0.06}
        pointRadius="size"
        pointLabel="label"
        pointsMerge={false}
      />
      {!orbitData && (
        <div className="absolute inset-0 flex flex-col items-center justify-center bg-[var(--color-surface)]/80 z-10 rounded-2xl backdrop-blur-sm">
          <div className="w-8 h-8 border-4 border-primary border-t-transparent rounded-full animate-spin mb-4"></div>
          <p className="text-primary font-label-mono animate-pulse text-sm">Calculating Live Trajectory Subpoints...</p>
        </div>
      )}
    </div>
  );
}
