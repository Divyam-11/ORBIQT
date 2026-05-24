"use client";
import { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';

const CustomTooltip = ({ active, payload, label }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-glass-surface border border-glass-border rounded-xl p-3 shadow-xl backdrop-blur-md text-white">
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
};

export default function Simulator() {
  const [passData, setPassData] = useState<any[]>([]);
  const [playbackData, setPlaybackData] = useState<any[]>([]);
  const [isPlaying, setIsPlaying] = useState(false);
  const [passId, setPassId] = useState<number | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);

  const fetchRandomPass = async () => {
    setIsPlaying(false);
    try {
      const res = await fetch("http://localhost:8000/simulate-test-pass");
      const data = await res.json();
      if (!data.error) {
        setPassData(data.records);
        setPassId(data.pass_id);
        setCurrentIndex(0);
        setPlaybackData([]);
      }
    } catch (e) {
      console.error(e);
    }
  };

  useEffect(() => {
    fetchRandomPass();
  }, []);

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

  const currentStatus = playbackData.length > 0 ? playbackData[playbackData.length - 1] : null;

  return (
    <div className="flex flex-col w-full pb-12">
      <header className="flex flex-col md:flex-row justify-between items-start md:items-end mb-8 gap-4 mt-4">
        <div>
          <h1 className="font-display-xl text-display-xl text-secondary tracking-tight">OrbiQT Continuous Simulator</h1>
          <p className="font-label-mono text-on-surface-variant uppercase tracking-[0.2em] mt-2 text-xs">Step-by-step Test Dataset Playback</p>
        </div>
        <div className="glass-card px-4 py-3 flex items-center gap-6 rounded-lg">
          <div className="flex items-center gap-2">
            <span className="pulse-live"></span>
            <span className="font-label-mono text-[12px] text-white">LIVE FEED</span>
          </div>
          <div className="h-4 w-[1px] bg-glass-border"></div>
          <div className="text-[12px] font-label-mono text-on-surface-variant">
            SIGNAL: <span className="text-signal-cyan">DECRYPTED</span>
          </div>
          <div className="text-[12px] font-label-mono text-on-surface-variant">
            FPS: <span className="text-signal-cyan">144.2</span>
          </div>
        </div>
      </header>

      <section className="glass-card p-6 mb-8 rounded-xl flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4 mt-2">
          <div className="w-12 h-12 shrink-0 rounded-full border border-signal-cyan flex items-center justify-center bg-signal-cyan/10">
            <span className="material-symbols-outlined text-signal-cyan text-[24px]" style={{ fontVariationSettings: "'FILL' 0" }}>satellite_alt</span>
          </div>
          <div>
            <h3 className="font-headline-md text-headline-md text-secondary">Pass ID: {passId || "Loading..."}</h3>
            <p className="text-[11px] font-label-mono text-on-surface-variant uppercase tracking-wider mt-1">Simulating 1 minute of satellite flight per real-world second. (BLIND TEST SET)</p>
          </div>
        </div>
        <div className="flex gap-3">
          <button onClick={fetchRandomPass} className="flex items-center gap-2 px-6 py-2 border border-glass-border bg-white/5 hover:bg-white/10 text-white rounded-sm font-label-mono text-[12px] transition-all cursor-pointer">
            <span className="material-symbols-outlined text-[18px]">refresh</span> Load New Pass
          </button>
          <button onClick={togglePlay} className={`flex items-center gap-2 px-8 py-2 rounded-sm font-label-mono text-[12px] font-bold transition-all cursor-pointer ${isPlaying ? 'bg-error-rose text-white border border-error-rose shadow-[0_0_15px_rgba(244,63,94,0.4)]' : 'bg-signal-cyan text-space-slate-dark hover:shadow-[0_0_20px_rgba(138,235,255,0.4)]'}`}>
            {isPlaying ? (
              <><span className="material-symbols-outlined text-[18px]" style={{ fontVariationSettings: "'FILL' 1" }}>pause</span> Pause</>
            ) : (
              <><span className="material-symbols-outlined text-[18px]" style={{ fontVariationSettings: "'FILL' 1" }}>play_arrow</span> Start Playback</>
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
              <div className="flex flex-wrap gap-6 items-center mb-1">
                <div className="flex items-center gap-2">
                  <span className="w-3 h-3 rounded-full bg-error-rose shrink-0 block shadow-[0_0_8px_#f43f5e]"></span>
                  <span className="text-[10px] font-label-mono text-on-surface-variant leading-none">Rain Rate (mm/h)</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="w-3 h-3 rounded-full bg-signal-cyan shrink-0 block shadow-[0_0_8px_#8aebff]"></span>
                  <span className="text-[10px] font-label-mono text-on-surface-variant leading-none">True SNR (dB) Target</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="w-3 h-3 rounded-full bg-data-blue shrink-0 block shadow-[0_0_8px_#3b82f6]"></span>
                  <span className="text-[10px] font-label-mono text-on-surface-variant leading-none">XGBoost Predicted Rank</span>
                </div>
              </div>
            </div>
            <div className="flex-1 w-full relative min-h-[400px] mt-2">
              <div className="absolute inset-0">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={playbackData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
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
        
                    <Line yAxisId="left" type="stepAfter" dataKey="snr_db" stroke="var(--color-signal-cyan)" strokeWidth={2} dot={{ r: 2 }} activeDot={{ r: 6 }} name="True SNR (dB) Target" isAnimationActive={false} />
                    <Line yAxisId="right" type="stepAfter" dataKey="predicted_rank" stroke="var(--color-data-blue)" strokeWidth={2} strokeDasharray="4 4" name="XGBoost Predicted Rank" isAnimationActive={false} />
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
                <p className="font-metrics-num text-[36px] text-data-blue">{currentStatus.predicted_rank.toFixed(0)}</p>
                {currentStatus.is_best_predicted && <span className="text-[10px] text-white font-bold tracking-widest mt-1 block">OPTIMAL WINDOW</span>}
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
              <span className="font-label-mono text-[12px]">Awaiting Data</span>
            </div>
          )}
        </div>
        <div className="mt-8 pt-6 border-t border-glass-border">
          <p className="text-[10px] text-on-surface-variant italic leading-relaxed opacity-60">
            The XGBoost Ranker observes the incoming trajectory and rain vectors to calculate optimal ranking relative to the rest of the pass.
          </p>
        </div>
      </div>

      <div className="glass-card p-6 rounded-xl flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <span className="material-symbols-outlined text-data-blue text-[18px]">psychology_alt</span>
          <h3 className="font-label-mono text-[12px] text-secondary tracking-widest">XAI INFERENCE LOG</h3>
        </div>
        <div className="space-y-2 max-h-[100px] overflow-y-auto custom-scrollbar">
          {playbackData.slice(-3).map((d, i) => (
            <div key={i} className="text-[10px] font-label-mono bg-black/30 p-2 rounded border border-white/5">
              <span className="text-signal-cyan">[{new Date(d.timestamp).toLocaleTimeString()}]</span> Model processed rank: {d.predicted_rank.toFixed(0)}
            </div>
          ))}
        </div>
      </div>
    </div>
      </div >

    <div className="col-span-12 grid grid-cols-1 md:grid-cols-4 gap-6">
      <div className="glass-card p-6 rounded-xl md:col-span-1 overflow-hidden group">
        <div className="flex flex-col h-full justify-between">
          <p className="font-label-mono text-[10px] text-on-surface-variant">SATELLITE HEALTH</p>
          <div className="my-4">
            <div className="flex justify-between items-end">
              <span className="font-metrics-num text-[32px] text-white">98%</span>
              <span className="text-success-emerald font-label-mono text-[10px] pb-2">+0.2%</span>
            </div>
            <div className="w-full bg-glass-border h-1 rounded-full overflow-hidden mt-1">
              <div className="bg-success-emerald h-full w-[98%] transition-all duration-1000"></div>
            </div>
          </div>
        </div>
      </div>
      <div className="glass-card p-6 rounded-xl md:col-span-2">
        <div className="flex justify-between items-start mb-4">
          <p className="font-label-mono text-[10px] text-on-surface-variant">ATMOSPHERIC PROFILE</p>
          <span className="material-symbols-outlined text-signal-cyan text-[18px]">cloud_sync</span>
        </div>
        <div className="grid grid-cols-3 gap-4">
          <div className="text-center p-3 bg-white/5 rounded">
            <span className="block text-[10px] font-label-mono text-on-surface-variant">TEMP</span>
            <span className="font-metrics-num text-[18px] text-white">-54°C</span>
          </div>
          <div className="text-center p-3 bg-white/5 rounded">
            <span className="block text-[10px] font-label-mono text-on-surface-variant">PRESSURE</span>
            <span className="font-metrics-num text-[18px] text-white">0.4 hPa</span>
          </div>
          <div className="text-center p-3 bg-white/5 rounded">
            <span className="block text-[10px] font-label-mono text-on-surface-variant">HUMIDITY</span>
            <span className="font-metrics-num text-[18px] text-white">12%</span>
          </div>
        </div>
        <div className="mt-4 flex gap-2">
          <div className="h-2 flex-grow bg-gradient-to-r from-signal-cyan via-data-blue to-error-rose rounded-full opacity-20"></div>
        </div>
      </div>
      <div className="glass-card p-6 rounded-xl md:col-span-1 flex flex-col justify-between">
        <div>
          <p className="font-label-mono text-[10px] text-on-surface-variant">ORBITAL POSITION</p>
          <div className="mt-4 flex items-center justify-between">
            <div className="font-label-mono">
              <span className="text-on-surface-variant block text-[10px]">LAT:</span>
              <span className="text-white">45.523° N</span>
            </div>
            <div className="font-label-mono">
              <span className="text-on-surface-variant block text-[10px]">LONG:</span>
              <span className="text-white">122.676° W</span>
            </div>
          </div>
        </div>
        <button className="w-full mt-4 py-2 border border-signal-cyan/30 text-signal-cyan font-label-mono text-[10px] hover:bg-signal-cyan/10 transition-all cursor-pointer">VIEW TRACKER</button>
      </div>
    </div>
    </div >
  );
}
