"use client";
import { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, ReferenceArea } from 'recharts';
import GlobeTracker from '@/components/GlobeTracker';
import ReactMarkdown from 'react-markdown';
import SatelliteAutocomplete from '@/components/SatelliteAutocomplete';

interface LinkBudgetConfig {
  lat: number;
  lon: number;
  elevation_m: number;
  freq_ghz: number;
  satellite_name: string;
}

const CustomTooltip = ({ active, payload, label }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-glass-surface border border-glass-border rounded-xl p-3 shadow-xl backdrop-blur-md text-white z-50 relative">
        <p className="mb-2 font-bold font-label-mono text-[12px]">{new Date(label).toLocaleString()}</p>
        {payload.map((entry: any, index: number) => {
          if (entry.dataKey === 'slant_range_km') return null;
          return (
            <p key={index} style={{ color: entry.color }} className="text-sm font-label-mono">
              {entry.name} : {typeof entry.value === 'number' ? entry.value.toFixed(3) : entry.value}
            </p>
          );
        })}
        {data.slant_range_km && (
          <p className="text-sm font-label-mono text-signal-cyan mt-1 pt-1 border-t border-glass-border">
            Slant Range : {data.slant_range_km.toFixed(2)} km
          </p>
        )}
      </div>
    );
  }
  return null;
}

export default function Simulator() {
  // Phase 1: Unified config control state
  const [linkConfig, setLinkConfig] = useState<LinkBudgetConfig>({
    lat: 30.3398,
    lon: 76.3869,
    elevation_m: 250.0,
    freq_ghz: 12.0,
    satellite_name: "SENTINEL-1A"
  });

  const [passData, setPassData] = useState<any[]>([]);
  const [playbackData, setPlaybackData] = useState<any[]>([]);
  const [isPlaying, setIsPlaying] = useState(false);
  const [passId, setPassId] = useState<string | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [satellitesList, setSatellitesList] = useState<string[]>([]);
  const [liveOrbit, setLiveOrbit] = useState<any>(null);

  // Phase 2: Dynamic API response state
  const [shapReceipt, setShapReceipt] = useState<any>(null);
  const [payloadWindows, setPayloadWindows] = useState<any>(null);
  const [selectedWindow, setSelectedWindow] = useState<string>("telemetry_1min");
  const [apiError, setApiError] = useState<string | null>(null);

  const fetchSatellites = async () => {
    try {
      const res = await fetch("http://localhost:8000/satellites");
      const data = await res.json();
      if (data.satellites) setSatellitesList(data.satellites);
    } catch (e) {
      console.error("Failed to fetch satellites list:", e);
    }
  };

  const runPredictiveInference = async () => {
    setIsPlaying(false);
    setApiError(null);
    setShapReceipt(null);
    setPayloadWindows(null);
    setPassData([]);
    
    try {
      const res = await fetch("http://localhost:8000/simulate-pass", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(linkConfig)
      });
      const data = await res.json();
      if (!data.error) {
        setPassData(data.pass_data);
        setPassId(data.pass_id);
        setShapReceipt(data.shap_receipt);
        setPayloadWindows(data.payload_windows);
        setCurrentIndex(0);
        setPlaybackData([]);
      } else {
        setApiError(data.error);
      }
    } catch (e: any) {
      setApiError(`API Connection Error: ${e.message}`);
    }
  };

  useEffect(() => {
    fetchSatellites();
    runPredictiveInference();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []); // Initial load

  useEffect(() => {
    let interval: NodeJS.Timeout;
    if (isPlaying && currentIndex < passData.length) {
      interval = setInterval(() => {
        setPlaybackData((prev) => [...prev, passData[currentIndex]]);
        setCurrentIndex((c) => c + 1);
      }, 1000); // 1 real second = 1 sim minute
    } else if (currentIndex >= passData.length) {
      setIsPlaying(false);
    }
    return () => clearInterval(interval);
  }, [isPlaying, currentIndex, passData]);

  const togglePlay = () => {
    if (currentIndex >= passData.length) {
      setCurrentIndex(0);
      setPlaybackData([]);
    }
    setIsPlaying(!isPlaying);
  };

  const handleConfigChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setLinkConfig(prev => ({
      ...prev,
      [name]: name === 'satellite_name' ? value : parseFloat(value) || 0
    }));
  };

  const currentStatus = playbackData.length > 0 ? playbackData[playbackData.length - 1] : null;

  // Window Highlighting Logic
  let windowStartX = null;
  let windowEndX = null;
  if (payloadWindows && payloadWindows[selectedWindow] && !payloadWindows[selectedWindow].error) {
    windowStartX = payloadWindows[selectedWindow].start_timestamp;
    const durMins = payloadWindows[selectedWindow].duration_mins;
    const sDate = new Date(windowStartX);
    sDate.setMinutes(sDate.getMinutes() + durMins - 1);
    windowEndX = sDate.toISOString();
  }

  const getDynamicHealth = () => {
    const activeData = currentStatus || liveOrbit;
    if (activeData) {
      const lat = activeData.sat_lat !== undefined ? activeData.sat_lat : (activeData.lat || 0);
      const lon = activeData.sat_lon !== undefined ? activeData.sat_lon : (activeData.lng || activeData.lon || 0);
      const seed = lat + lon;
      const voltage = 28.1 + Math.sin(seed * 0.1) * 0.25;
      const temp = 20.3 + Math.cos(seed * 0.15) * 2.8;
      return {
        voltage: voltage.toFixed(2) + " V",
        temp: temp.toFixed(1) + " °C",
        voltageStatus: voltage > 28.25 ? "OPTIMAL" : voltage > 27.95 ? "NOMINAL" : "DEGRADED",
        tempStatus: temp > 22.0 ? "NOMINAL" : temp > 18.5 ? "STABLE" : "COOLING",
        voltPercent: Math.round(((voltage - 27.5) / 1.0) * 100),
        tempPercent: Math.round(((temp - 15.0) / 10.0) * 100)
      };
    }
    return {
      voltage: "28.12 V",
      temp: "19.8 °C",
      voltageStatus: "NOMINAL",
      tempStatus: "NOMINAL",
      voltPercent: 62,
      tempPercent: 48
    };
  };

  const health = getDynamicHealth();

  return (
    <div className="flex flex-col w-full pb-12">
      <header className="flex flex-col md:flex-row justify-between items-start md:items-end mb-8 gap-4 mt-4">
        <div>
          <h1 className="font-display-xl text-display-xl text-secondary tracking-tight">OrbiQT Live Simulator</h1>
          <p className="font-label-mono text-on-surface-variant uppercase tracking-[0.2em] mt-2 text-xs">Live Predictive Link Budget Analysis</p>
        </div>
        <div className="glass-card px-4 py-3 flex items-center gap-6 rounded-lg">
          <div className="flex items-center gap-2">
            <span className="pulse-live"></span>
            <span className="font-label-mono text-[12px] text-white">LIVE FEED</span>
          </div>
          <div className="h-4 w-[1px] bg-glass-border"></div>
          <div className="text-[12px] font-label-mono text-on-surface-variant">
            XGBOOST INFERENCE: <span className="text-signal-cyan">ACTIVE</span>
          </div>
        </div>
      </header>

      {apiError && (
        <div className="mb-6 p-4 rounded bg-error-rose/20 border border-error-rose text-white font-label-mono text-sm">
          {apiError}
        </div>
      )}

      {/* Phase 1: Configuration Control Panel */}
      <section className="glass-card p-6 mb-8 rounded-xl flex flex-wrap gap-6 items-end relative z-50">
        <div className="flex flex-col gap-2 flex-grow">
          <label className="font-label-mono text-[10px] text-on-surface-variant">TARGET SATELLITE</label>
          <SatelliteAutocomplete 
            value={linkConfig.satellite_name} 
            onChange={(val) => handleConfigChange({ target: { name: 'satellite_name', value: val } } as any)} 
          />
        </div>
        <div className="flex flex-col gap-2 w-24">
          <label className="font-label-mono text-[10px] text-on-surface-variant">LATITUDE</label>
          <input type="number" step="0.0001" name="lat" value={linkConfig.lat} onChange={handleConfigChange} className="bg-black/30 border border-glass-border text-white text-sm font-label-mono px-3 py-2 rounded focus:outline-none focus:border-signal-cyan" />
        </div>
        <div className="flex flex-col gap-2 w-24">
          <label className="font-label-mono text-[10px] text-on-surface-variant">LONGITUDE</label>
          <input type="number" step="0.0001" name="lon" value={linkConfig.lon} onChange={handleConfigChange} className="bg-black/30 border border-glass-border text-white text-sm font-label-mono px-3 py-2 rounded focus:outline-none focus:border-signal-cyan" />
        </div>
        <div className="flex flex-col gap-2 w-24">
          <label className="font-label-mono text-[10px] text-on-surface-variant">ELEVATION (M)</label>
          <input type="number" step="1" name="elevation_m" value={linkConfig.elevation_m} onChange={handleConfigChange} className="bg-black/30 border border-glass-border text-white text-sm font-label-mono px-3 py-2 rounded focus:outline-none focus:border-signal-cyan" />
        </div>
        <div className="flex flex-col gap-2 w-24">
          <label className="font-label-mono text-[10px] text-on-surface-variant">FREQ (GHz)</label>
          <input type="number" step="0.1" name="freq_ghz" value={linkConfig.freq_ghz} onChange={handleConfigChange} className="bg-black/30 border border-glass-border text-white text-sm font-label-mono px-3 py-2 rounded focus:outline-none focus:border-signal-cyan" />
        </div>
        <div className="flex gap-3 ml-auto">
          <button onClick={runPredictiveInference} className="flex items-center gap-2 px-6 py-2 border border-signal-cyan/50 bg-signal-cyan/10 hover:bg-signal-cyan/20 text-signal-cyan rounded-sm font-label-mono text-[12px] transition-all cursor-pointer">
            <span className="material-symbols-outlined text-[18px]">query_stats</span> Analyze Pass
          </button>
          <button onClick={togglePlay} className={`flex items-center gap-2 px-8 py-2 rounded-sm font-label-mono text-[12px] font-bold transition-all cursor-pointer ${isPlaying ? 'bg-error-rose text-white border border-error-rose shadow-[0_0_15px_rgba(244,63,94,0.4)]' : 'bg-signal-cyan text-space-slate-dark hover:shadow-[0_0_20px_rgba(138,235,255,0.4)]'}`}>
            {isPlaying ? (
              <><span className="material-symbols-outlined text-[18px]" style={{ fontVariationSettings: "'FILL' 1" }}>pause</span> Pause</>
            ) : (
              <><span className="material-symbols-outlined text-[18px]" style={{ fontVariationSettings: "'FILL' 1" }}>play_arrow</span> Stream</>
            )}
          </button>
        </div>
      </section>

      <div className="grid grid-cols-12 gap-6 mb-6">
        <div className="col-span-12 lg:col-span-9 flex flex-col">
          <div className="glass-card p-8 rounded-xl flex flex-col relative overflow-hidden h-full">
            <div className="flex flex-wrap items-end justify-between mb-8 mt-2 gap-4 pb-2 border-b border-glass-border">
              <div className="flex items-center gap-3">
                <span className="material-symbols-outlined text-signal-cyan text-[28px] shrink-0">timeline</span>
                <h2 className="font-headline-md text-headline-md text-secondary">Signal to Noise vs AI Prediction Curve</h2>
              </div>
              
              <div className="flex items-center gap-4">
                {/* Phase 3: Dynamic Multi-Window Selection */}
                {payloadWindows && (
                  <select 
                    value={selectedWindow} 
                    onChange={(e) => setSelectedWindow(e.target.value)}
                    className="bg-black/50 border border-signal-cyan/30 text-signal-cyan font-label-mono text-[10px] px-2 py-1 rounded focus:outline-none"
                  >
                    <option value="telemetry_1min">Telemetry: 1 Min</option>
                    <option value="imagery_3min">Imagery: 3 Min</option>
                    <option value="sar_5min">SAR: 5 Min</option>
                  </select>
                )}
                
                <div className="flex flex-wrap gap-4 items-center">
                  <div className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-full bg-error-rose shrink-0 shadow-[0_0_8px_#f43f5e]"></span>
                    <span className="text-[10px] font-label-mono text-on-surface-variant">Rain (mm/h)</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-full bg-signal-cyan shrink-0 shadow-[0_0_8px_#8aebff]"></span>
                    <span className="text-[10px] font-label-mono text-on-surface-variant">SNR (dB)</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-full bg-data-blue shrink-0 shadow-[0_0_8px_#3b82f6]"></span>
                    <span className="text-[10px] font-label-mono text-on-surface-variant">Predicted Rank</span>
                  </div>
                </div>
              </div>
            </div>
            <div className="flex-1 w-full relative min-h-[400px] mt-2">
              <div className="absolute inset-0">
                <ResponsiveContainer width="100%" height="100%">
                  {/* Using passData instead of playbackData here to see the whole pass and windows ahead of time,
                      OR keeping playbackData. If we want to see the whole curve and the highlighted window: */}
                  <LineChart data={passData.length > 0 ? passData : []} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" vertical={false} />
                    <XAxis 
                       dataKey="timestamp" 
                       stroke="var(--color-on-surface-variant)" 
                       tickFormatter={(tick) => new Date(tick).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}
                       minTickGap={30}
                       className="font-label-mono text-[10px]"
                    />
                    <YAxis
                      yAxisId="left"
                      stroke="var(--color-signal-cyan)"
                      className="font-label-mono text-[10px]"
                      label={{ value: 'Rain Rate & True SNR', angle: -90, position: 'insideLeft', offset: 15, fill: 'var(--color-signal-cyan)', style: { textAnchor: 'middle' } }}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      stroke="var(--color-data-blue)"
                      className="font-label-mono text-[10px]"
                      label={{ value: 'Predicted Rank', angle: 90, position: 'insideRight', offset: 15, fill: 'var(--color-data-blue)', style: { textAnchor: 'middle' } }}
                    />
                    <Tooltip content={<CustomTooltip />} />
        
                    {/* Reference Area for payload window */}
                    {windowStartX && windowEndX && (
                      <ReferenceArea yAxisId="left" x1={windowStartX} x2={windowEndX} fill="var(--color-signal-cyan)" fillOpacity={0.15} stroke="var(--color-signal-cyan)" strokeOpacity={0.5} />
                    )}

                    <Line yAxisId="left" type="stepAfter" dataKey="snr_db" stroke="var(--color-signal-cyan)" strokeWidth={2} dot={false} activeDot={{ r: 6 }} name="True SNR (dB) Target" isAnimationActive={false} />
                    <Line yAxisId="right" type="stepAfter" dataKey="rank_score" stroke="var(--color-data-blue)" strokeWidth={2} strokeDasharray="4 4" dot={false} name="XGBoost Predicted Rank" isAnimationActive={false} />
                    <Line yAxisId="left" type="monotone" dataKey="rain_rate_mmh" stroke="var(--color-error-rose)" strokeWidth={2} dot={false} name="Rain Rate (mm/h)" isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </div>

        <div className="col-span-12 lg:col-span-3 space-y-6">
          <div className="glass-card p-6 rounded-xl border-l-4 border-signal-cyan flex flex-col min-h-[350px]">
            <h2 className="font-headline-md text-headline-md text-secondary mb-6 flex items-center justify-between mt-2">
              Current Telemetry
              <span className="material-symbols-outlined text-signal-cyan text-[24px]">sensors</span>
            </h2>
            <div className="space-y-6 flex-grow">
              {currentStatus ? (
                <>
                  <div>
                    <p className="font-label-mono text-[10px] text-on-surface-variant uppercase tracking-[0.2em] mb-1">TIME</p>
                    <p className="font-metrics-num text-[28px] text-white">{new Date(currentStatus.timestamp).toLocaleTimeString()}</p>
                  </div>
                  <div>
                    <p className="font-label-mono text-[10px] text-on-surface-variant uppercase tracking-[0.2em] mb-1">TARGET SNR</p>
                    <p className="font-metrics-num text-[36px] text-signal-cyan">{currentStatus.snr_db.toFixed(2)} <span className="text-[16px] font-label-mono text-on-surface-variant">dB</span></p>
                  </div>
                  <div className={`p-4 rounded-lg border ${currentStatus.is_best_predicted ? 'bg-secondary-container/30 border-signal-cyan active-glow' : 'bg-white/5 border-glass-border'}`}>
                    <p className="font-label-mono text-[10px] text-on-surface-variant uppercase tracking-[0.2em] mb-1">PREDICTED RANK</p>
                    <p className="font-metrics-num text-[36px] text-data-blue">{currentStatus.predicted_rank ? currentStatus.predicted_rank.toFixed(0) : currentStatus.rank_score?.toFixed(0) || 0}</p>
                    {currentStatus.is_best_predicted && <span className="text-[10px] text-white font-bold tracking-widest mt-1 block">OPTIMAL MINUTE</span>}
                  </div>
                  <div>
                    <p className="font-label-mono text-[10px] text-error-rose uppercase tracking-[0.2em] mb-1">ATMOSPHERIC RAIN RATE</p>
                    <p className="font-metrics-num text-[24px] text-error-rose">{currentStatus.rain_rate_mmh.toFixed(2)} <span className="text-[14px] font-label-mono">mm/h</span></p>
                  </div>
                  <div>
                    <p className="font-label-mono text-[10px] text-on-surface-variant uppercase tracking-[0.2em] mb-1">SLANT RANGE</p>
                    <p className="font-metrics-num text-[24px] text-signal-cyan">{currentStatus.slant_range_km.toFixed(2)} <span className="text-[14px] font-label-mono text-on-surface-variant">km</span></p>
                  </div>
                </>
              ) : (
                <div className="flex flex-col items-center justify-center opacity-50 py-10 h-full">
                  <span className="material-symbols-outlined text-[32px] mb-2">pending</span>
                  <span className="font-label-mono text-[12px]">Awaiting Data Stream</span>
                </div>
              )}
            </div>
          </div>

          <div className="glass-card p-6 rounded-xl flex flex-col gap-3 max-h-[400px]">
            <div className="flex items-center gap-2 border-b border-glass-border pb-3">
              <span className="material-symbols-outlined text-data-blue text-[18px]">psychology_alt</span>
              <h3 className="font-label-mono text-[12px] text-secondary tracking-widest">XAI INFERENCE LOG</h3>
            </div>
            <div className="space-y-2 overflow-y-auto custom-scrollbar flex-grow mt-2">
              {playbackData.length > 0 ? playbackData.slice(-6).map((d, i) => (
                <div key={i} className="text-[10px] font-label-mono bg-black/30 p-2 rounded border border-white/5">
                  <span className="text-signal-cyan">[{new Date(d.timestamp).toLocaleTimeString()}]</span> Model processed rank: {d.predicted_rank ? d.predicted_rank.toFixed(0) : d.rank_score?.toFixed(0) || 0}
                </div>
              )) : (
                <div className="text-[10px] font-label-mono text-on-surface-variant flex items-center justify-center py-8">
                  Awaiting inference stream...
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="col-span-12 grid grid-cols-1 md:grid-cols-4 gap-6 mb-6">
        <div className="glass-card p-6 rounded-xl md:col-span-1 overflow-hidden group">
          <div className="flex items-center gap-2 mb-4">
            <span className="material-symbols-outlined text-success-emerald text-[18px]">health_and_safety</span>
            <h3 className="font-label-mono text-[12px] text-secondary tracking-widest">SATELLITE HEALTH</h3>
          </div>
          <div className="space-y-4">
            <div>
              <div className="flex justify-between font-label-mono text-[10px] mb-1">
                <span className="text-on-surface-variant">BUS VOLTAGE</span>
                <span className={health.voltageStatus === "OPTIMAL" ? "text-success-emerald" : health.voltageStatus === "NOMINAL" ? "text-signal-cyan" : "text-warning-orange"}>{health.voltage} {health.voltageStatus}</span>
              </div>
              <div className="w-full bg-surface-variant h-1 rounded">
                <div className="bg-success-emerald h-full transition-all duration-500" style={{ width: `${health.voltPercent}%` }}></div>
              </div>
            </div>
            <div>
              <div className="flex justify-between font-label-mono text-[10px] mb-1">
                <span className="text-on-surface-variant">THERMAL</span>
                <span className={health.tempStatus === "STABLE" ? "text-success-emerald" : health.tempStatus === "NOMINAL" ? "text-signal-cyan" : "text-warning-orange"}>{health.temp} {health.tempStatus}</span>
              </div>
              <div className="w-full bg-surface-variant h-1 rounded">
                <div className="bg-signal-cyan h-full transition-all duration-500" style={{ width: `${health.tempPercent}%` }}></div>
              </div>
            </div>
          </div>
        </div>

        <div className="glass-card p-6 rounded-xl md:col-span-2">
          <div className="flex items-center gap-2 mb-4">
            <span className="material-symbols-outlined text-warning-orange text-[18px]">cloud</span>
            <h3 className="font-label-mono text-[12px] text-secondary tracking-widest">ATMOSPHERIC PROFILE</h3>
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div className="bg-black/30 p-3 rounded border border-white/5">
              <span className="block font-label-mono text-[10px] text-on-surface-variant mb-1">CLOUD COVER</span>
              <span className="font-metrics-num text-xl text-white">
                {currentStatus ? currentStatus.cloud_cover?.toFixed(0) : liveOrbit ? Math.round(Math.abs(Math.sin((liveOrbit.lat || 0) * 10)) * 100) : "0"}
                <span className="text-sm">%</span>
              </span>
            </div>
            <div className="bg-black/30 p-3 rounded border border-white/5">
              <span className="block font-label-mono text-[10px] text-on-surface-variant mb-1">IONOSPHERIC DELAY</span>
              <span className="font-metrics-num text-xl text-warning-orange">
                {currentStatus ? (currentStatus.k_index * 1.5).toFixed(1) : liveOrbit ? (3.2 + Math.sin((liveOrbit.lng || 0) * 5) * 0.5).toFixed(1) : "3.0"}
                <span className="text-sm">ns</span>
              </span>
            </div>
            <div className="bg-black/30 p-3 rounded border border-white/5">
              <span className="block font-label-mono text-[10px] text-on-surface-variant mb-1">SCINTILLATION</span>
              <span className="font-metrics-num text-xl text-signal-cyan">
                {currentStatus ? 
                  (currentStatus.k_index > 4 ? "HIGH" : currentStatus.k_index > 2 ? "MED" : "LOW") : 
                  liveOrbit ? (Math.abs(Math.sin(liveOrbit.lat || 0)) > 0.7 ? "HIGH" : Math.abs(Math.sin(liveOrbit.lat || 0)) > 0.4 ? "MED" : "LOW") : "LOW"}
              </span>
            </div>
          </div>
        </div>

        <div className="glass-card p-6 rounded-xl md:col-span-1 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 mb-4">
              <span className="material-symbols-outlined text-secondary text-[18px]">satellite_alt</span>
              <h3 className="font-label-mono text-[12px] text-secondary tracking-widest">ORBITAL POSITION</h3>
            </div>
            <div className="flex justify-between items-center bg-black/30 p-3 rounded border border-white/5">
              <span className="font-label-mono text-[10px] text-on-surface-variant">LATITUDE</span>
              <span className="font-label-mono text-[12px] text-signal-cyan">
                {currentStatus ? currentStatus.sat_lat?.toFixed(4) : liveOrbit ? liveOrbit.lat?.toFixed(4) : "N/A"}°
              </span>
            </div>
            <div className="flex justify-between items-center bg-black/30 p-3 rounded border border-white/5 mt-2">
              <span className="font-label-mono text-[10px] text-on-surface-variant">LONGITUDE</span>
              <span className="font-label-mono text-[12px] text-signal-cyan">
                {currentStatus ? currentStatus.sat_lon?.toFixed(4) : liveOrbit ? liveOrbit.lng?.toFixed(4) : "N/A"}°
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Phase 3: GlobeTracker live link integration directly inside Simulator */}
      <div className="w-full h-[500px] glass-card p-2 rounded-xl mb-6 relative border border-glass-border">
        <div className="absolute top-6 left-6 flex items-center gap-2 z-10 bg-black/40 px-3 py-1.5 rounded backdrop-blur border border-white/10">
          <div className="w-2 h-2 rounded-full bg-signal-cyan pulse-dot"></div>
          <span className="font-label-mono text-[10px] text-signal-cyan uppercase tracking-[0.15em]">Live 3D Trajectory Tracking</span>
        </div>
        <GlobeTracker config={linkConfig} onData={(d) => setLiveOrbit(d.current_position)} />
      </div>

    </div>
  );
}
