"use client";

import React, { useState, useEffect } from 'react';
import GlobeTracker from '@/components/GlobeTracker';
import SatelliteAutocomplete from '@/components/SatelliteAutocomplete';

export default function Home() {
  const [selectedSatellite, setSelectedSatellite] = useState('SENTINEL-1A');
  const [satellitesList, setSatellitesList] = useState<string[]>([]);
  const [telemetry, setTelemetry] = useState<any>(null);

  useEffect(() => {
    const fetchSatellites = async () => {
      try {
        const res = await fetch("http://localhost:8000/satellites");
        const json = await res.json();
        if (json.satellites) setSatellitesList(json.satellites);
      } catch (e) {
        console.error("Failed to fetch satellites:", e);
      }
    };
    fetchSatellites();
  }, []);

  const globeConfig = {
    satellite_name: selectedSatellite,
    lat: 30.3398,
    lon: 76.3869,
    elevation_m: 250.0,
    freq_ghz: 12.0
  };

  return (
    <>
      <div className="flex-1 flex gap-6 min-h-0">
        <div className="flex-grow bg-glass-surface/40 backdrop-blur-md border border-glass-border rounded-xl relative overflow-hidden flex items-center justify-center">
          <div className="absolute top-4 left-4 flex flex-col gap-2 z-10">
            <div className="flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-secondary pulse-dot"></div>
              <span className="font-label-mono text-label-mono text-secondary uppercase tracking-[0.15em]">Live Spatial Interface</span>
            </div>
            <div className="flex items-center gap-2 mt-2 bg-black/40 p-2 rounded border border-white/5 backdrop-blur-md">
              <label className="font-label-mono text-[10px] text-on-surface-variant uppercase">TARGET:</label>
              <SatelliteAutocomplete
                value={selectedSatellite}
                onChange={(val) => setSelectedSatellite(val)}
                className="w-48"
                inputClassName="bg-black/50 text-signal-cyan text-[10px]"
              />
            </div>
          </div>
          <div className="absolute bottom-4 right-4 font-label-mono text-label-mono text-on-surface-variant z-10 bg-space-slate-dark/60 px-2 py-1 border border-glass-border rounded">
            {telemetry ? 
              `LAT: ${telemetry.lat?.toFixed(2)}° | LON: ${telemetry.lng?.toFixed(2)}° | ALT: ${telemetry.alt?.toFixed(0)}km` : 
              "CALCULATING ORBIT..."}
          </div>
          <div className="w-full h-full absolute inset-0 z-0">
            <GlobeTracker config={globeConfig} onData={(d) => setTelemetry(d.current_position)} />
          </div>
        </div>

        <div className="w-80 flex flex-col gap-6 overflow-y-auto pr-1 custom-scrollbar">
          <div className="bg-glass-surface backdrop-blur-md border border-glass-border rounded-lg p-4 hover:border-secondary/50 transition-colors">
            <div className="flex justify-between items-center mb-2">
              <span className="font-label-mono text-label-mono text-on-surface-variant">SLANT RANGE</span>
              <span className="material-symbols-outlined text-secondary" style={{ fontVariationSettings: "'FILL' 0" }}>radar</span>
            </div>
            <div className="font-metrics-num text-metrics-num text-secondary">
              {telemetry ? telemetry.slant_range_km?.toLocaleString(undefined, {maximumFractionDigits:0}) : "..."}<span className="text-body-md text-on-surface-variant ml-1">km</span>
            </div>
            <div className="mt-3 h-1 bg-surface-variant rounded-full overflow-hidden">
              <div className="h-full bg-secondary" style={{ width: telemetry ? `${Math.min(100, Math.max(5, (5000 - telemetry.slant_range_km)/50))}%` : '0%' }}></div>
            </div>
          </div>
          
          <div className="bg-glass-surface backdrop-blur-md border border-glass-border rounded-lg p-4 hover:border-secondary/50 transition-colors">
            <div className="flex justify-between items-center mb-2">
              <span className="font-label-mono text-label-mono text-on-surface-variant">RAIN RATE ATTEN.</span>
              <span className="material-symbols-outlined text-warning-orange" style={{ fontVariationSettings: "'FILL' 0" }}>weather_mix</span>
            </div>
            <div className="font-metrics-num text-metrics-num text-warning-orange">
              {telemetry ? telemetry.rain_atten?.toFixed(1) : "..."}<span className="text-body-md text-on-surface-variant ml-1">dB</span>
            </div>
            <div className="mt-3 flex items-end gap-1 h-8">
              <div className="w-full bg-surface-variant h-1/4 rounded-t-sm"></div>
              <div className="w-full bg-surface-variant h-2/4 rounded-t-sm"></div>
              <div className="w-full bg-surface-variant h-1/4 rounded-t-sm"></div>
              <div className="w-full bg-warning-orange h-3/4 rounded-t-sm"></div>
              <div className="w-full bg-warning-orange h-full rounded-t-sm"></div>
            </div>
          </div>
          
          <div className="bg-glass-surface backdrop-blur-md border border-glass-border rounded-lg p-4 hover:border-secondary/50 transition-colors">
            <div className="flex justify-between items-center mb-2">
              <span className="font-label-mono text-label-mono text-on-surface-variant">SIGNAL-TO-NOISE (SNR)</span>
              <span className="material-symbols-outlined text-success-emerald" style={{ fontVariationSettings: "'FILL' 0" }}>network_check</span>
            </div>
            <div className="font-metrics-num text-metrics-num text-success-emerald">
              {telemetry ? telemetry.snr_db?.toFixed(1) : "..."}<span className="text-body-md text-on-surface-variant ml-1">dB</span>
            </div>
            <div className="mt-2 text-badge-cap font-badge-cap text-success-emerald bg-success-emerald/10 inline-block px-2 py-1 rounded">
              {telemetry ? (telemetry.snr_db > 10 ? "OPTIMAL" : telemetry.snr_db > 0 ? "MARGINAL" : "DEGRADED") : "..."}
            </div>
          </div>
          
          <div className="bg-glass-surface backdrop-blur-md border border-glass-border rounded-lg p-4 flex-grow flex flex-col">
            <div className="flex justify-between items-center mb-4">
              <span className="font-label-mono text-label-mono text-secondary">AI INFERENCE LOG</span>
            </div>
            <div className="flex-grow font-label-mono text-xs text-on-surface-variant space-y-2 opacity-80 overflow-hidden">
              <div className="border-l-2 border-secondary pl-2">&gt; Model X-Alpha active</div>
              <div className="border-l-2 border-surface-variant pl-2">&gt; Detecting anomaly...</div>
              <div className="border-l-2 border-warning-orange pl-2 text-warning-orange">&gt; Cloud cover high</div>
              <div className="border-l-2 border-surface-variant pl-2">&gt; Adjusting freq band</div>
              <div className="border-l-2 border-success-emerald pl-2 text-success-emerald">&gt; Lock acquired</div>
              <div className="border-l-2 border-surface-variant pl-2">&gt; Processing packet_0x44</div>
            </div>
          </div>
        </div>
      </div>

      <div className="h-48 bg-glass-surface/60 backdrop-blur-md border border-glass-border rounded-xl p-4 flex flex-col shrink-0">
        <div className="flex justify-between items-center mb-4">
          <h3 className="font-label-mono text-label-mono text-secondary tracking-widest">TRANSMISSION TIMELINE</h3>
          <div className="flex gap-2">
            <button className="text-on-surface-variant hover:text-secondary cursor-pointer"><span className="material-symbols-outlined text-sm">zoom_in</span></button>
            <button className="text-on-surface-variant hover:text-secondary cursor-pointer"><span className="material-symbols-outlined text-sm">zoom_out</span></button>
          </div>
        </div>
        <div className="relative flex-grow border-t border-glass-border mt-2">
          <div className="absolute top-0 bottom-0 w-px bg-error-rose left-1/3 z-10">
            <div className="absolute -top-2 -left-1 w-2 h-2 rounded-full bg-error-rose shadow-[0_0_8px_#f43f5e]"></div>
          </div>
          <div className="absolute top-4 left-10 w-32 h-8 bg-surface-variant/50 border border-surface-variant rounded flex items-center justify-center font-label-mono text-[10px] text-on-surface-variant">
            PASS 01A
          </div>
          <div className="absolute top-4 left-1/3 w-48 h-8 bg-secondary/20 border border-secondary rounded flex items-center px-2 gap-2 shadow-[0_0_10px_rgba(93,230,255,0.1)]">
            <span className="w-1.5 h-1.5 rounded-full bg-secondary pulse-dot"></span>
            <span className="font-label-mono text-[10px] text-secondary">ACTIVE UPLINK</span>
          </div>
          <div className="absolute top-4 left-[70%] w-24 h-8 bg-surface-variant/50 border border-surface-variant rounded flex items-center justify-center font-label-mono text-[10px] text-on-surface-variant">
            PASS 02B
          </div>
          <div className="absolute bottom-0 w-full flex justify-between font-label-mono text-[10px] text-on-surface-variant opacity-50 px-2">
            <span>T-15m</span>
            <span>T-10m</span>
            <span>T-5m</span>
            <span className="text-error-rose">NOW</span>
            <span>T+5m</span>
            <span>T+10m</span>
            <span>T+15m</span>
          </div>
        </div>
      </div>
    </>
  );
}
