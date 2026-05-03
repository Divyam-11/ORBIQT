"use client";
import { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';
import { Play, Pause, RefreshCw, Activity } from 'lucide-react';

const CustomTooltip = ({ active, payload, label }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-[var(--color-surface-container-high)] border border-primary/20 rounded-xl p-3 shadow-xl">
        <p className="mb-2 font-bold text-on-surface">{new Date(label).toLocaleString()}</p>
        {payload.map((entry: any, index: number) => {
           if (entry.dataKey === 'slant_range_km') return null; 
           return (
             <p key={index} style={{ color: entry.color }} className="text-sm font-label-mono">
               {entry.name} : {typeof entry.value === 'number' ? entry.value.toFixed(3) : entry.value}
             </p>
           );
        })}
        {data.slant_range_km && (
          <p className="text-sm font-label-mono text-primary mt-1 pt-1 border-t border-primary/20">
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
  const isSimulationComplete = passData.length > 0 && currentIndex >= passData.length;
  const optimalMinute = passData.find((r) => r.is_best_predicted);

  return (
    <div className="h-full flex flex-col font-body-md">
      <header className="mb-6">
         <h1 className="text-display-xl font-bold text-primary mb-2 tracking-tighter">
          OrbiQT Continuous Simulator
        </h1>
        <p className="text-outline text-body-lg">Step-by-step Test Dataset Playback</p>
      </header>

      <div className="flex flex-col gap-6">
        <div className="glass-card rounded-2xl p-6 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold mb-1">Pass ID: {passId || "Loading..."}</h2>
            <p className="text-outline text-sm">Simulating 1 minute of satellite flight per real-world second. (BLIND TEST SET)</p>
          </div>
          <div className="flex flex-wrap gap-4">
            <button 
              onClick={fetchRandomPass}
              className="flex items-center gap-2 px-4 py-2 hover:bg-surface-variant border border-primary/20 rounded-lg transition-colors cursor-pointer"
            >
              <RefreshCw className="w-4 h-4 text-primary" /> <span className="hidden md:inline text-primary">Load New Pass</span>
            </button>
            <button 
              onClick={togglePlay}
              className={`flex items-center gap-2 px-6 py-2 rounded-lg font-bold shadow-[0_0_15px_rgba(34,211,238,0.2)] transition-colors cursor-pointer ${isPlaying ? 'bg-[var(--color-secondary-container)] hover:opacity-80 text-white border border-[var(--color-secondary-fixed)]' : 'bg-primary hover:bg-primary/80 text-[var(--color-on-primary-fixed)]'}`}
            >
              {isPlaying ? <><Pause className="w-4 h-4" /> Pause</> : <><Play className="w-4 h-4" /> Start Playback</>}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
          <div className="xl:col-span-3 glass-card rounded-2xl p-6 relative min-h-[500px]">
             <h3 className="font-semibold text-lg mb-4 flex items-center gap-2 text-primary">
               <Activity className="w-5 h-5" />
               Signal to Noise vs AI Prediction Curve
             </h3>
             <div className="h-[400px] w-full mt-8">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={playbackData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                    <XAxis 
                       dataKey="timestamp" 
                       stroke="var(--color-outline)" 
                       tickFormatter={(tick) => new Date(tick).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}
                       minTickGap={30}
                    />
                    <YAxis yAxisId="left" stroke="var(--color-primary)" label={{ value: 'Target SNR (dB)', angle: -90, position: 'insideLeft', style: { fill: 'var(--color-primary)' } }} />
                    <YAxis yAxisId="right" orientation="right" stroke="var(--color-secondary-fixed)" label={{ value: 'XAI Predicted Rank', angle: 90, position: 'insideRight', style: { fill: 'var(--color-secondary-fixed)' } }} />
                    <Tooltip content={<CustomTooltip />} />
                    <Legend verticalAlign="top" height={36} wrapperStyle={{ top: -20, right: 0 }} />
                    
                    <Line yAxisId="left" type="stepAfter" dataKey="snr_db" stroke="var(--color-primary)" strokeWidth={3} dot={{ r: 4 }} activeDot={{ r: 8 }} name="True SNR (dB) Target" isAnimationActive={false} />
                    <Line yAxisId="right" type="stepAfter" dataKey="predicted_rank" stroke="var(--color-secondary-fixed)" strokeWidth={3} strokeDasharray="5 5" name="XGBoost Predicted Rank" isAnimationActive={false} />
                    <Line yAxisId="left" type="monotone" dataKey="rain_rate_mmh" stroke="#f43f5e" strokeWidth={2} dot={false} name="Rain Rate (mm/h)" isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
             </div>
          </div>

          <div className="glass-card rounded-2xl p-6 flex flex-col gap-4">
             <h3 className="font-semibold text-lg border-b border-primary/20 pb-2">
               {isSimulationComplete ? "Optimal Window Summary" : "Current Telemetry"}
             </h3>
             {isSimulationComplete && optimalMinute ? (
               <div className="space-y-4">
                 <div className="p-4 rounded-xl shadow-lg bg-[var(--color-secondary-container)]/20 border-2 border-[var(--color-secondary-fixed)] shadow-[0_0_15px_rgba(216,226,255,0.2)]">
                   <p className="text-outline text-xs uppercase tracking-widest text-[var(--color-secondary-fixed)] font-bold">XAI Optimal Rank</p>
                   <p className="text-4xl font-bold font-metrics-num text-[var(--color-secondary-fixed)]">{optimalMinute.predicted_rank.toFixed(0)}</p>
                   <span className="text-[10px] text-white mt-2 block font-extrabold tracking-widest">HIGHEST CONFIDENCE FOR PAYLOAD DUMP</span>
                 </div>
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest">Best Transmission Time</p>
                   <p className="text-2xl font-metrics-num text-white">{new Date(optimalMinute.timestamp).toLocaleTimeString()}</p>
                 </div>
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest text-primary">Target SNR Achievable</p>
                   <p className="text-3xl font-bold font-metrics-num text-primary">{optimalMinute.snr_db.toFixed(2)} dB</p>
                 </div>
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest text-[#22d3ee]">Slant Range at Peak</p>
                   <p className="text-2xl font-bold font-metrics-num text-[#22d3ee]">{optimalMinute.slant_range_km.toFixed(2)} km</p>
                 </div>
                 <button onClick={togglePlay} className="mt-6 w-full py-3 bg-primary hover:bg-primary/80 rounded-lg font-bold text-[var(--color-on-primary-fixed)] transition-colors flex items-center justify-center gap-2 cursor-pointer shadow-[0_0_15px_rgba(34,211,238,0.2)]">
                    <RefreshCw className="w-5 h-5" /> Replay Simulation
                 </button>
               </div>
             ) : currentStatus ? (
               <div className="space-y-4">
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest">Time</p>
                   <p className="text-xl font-metrics-num">{new Date(currentStatus.timestamp).toLocaleTimeString()}</p>
                 </div>
                 <div className={`p-3 rounded-lg ${currentStatus.is_best_actual ? 'bg-primary/20 border border-primary' : ''}`}>
                   <p className="text-outline text-xs uppercase tracking-widest text-primary">Target SNR</p>
                   <p className="text-3xl font-bold font-metrics-num text-primary">{currentStatus.snr_db.toFixed(2)} dB</p>
                   {currentStatus.is_best_actual && <span className="text-xs text-primary mt-1 block font-bold tracking-wide">TRUE PHYSICAL PEAK</span>}
                 </div>
                 <div className={`p-4 rounded-xl shadow-lg ${currentStatus.is_best_predicted ? 'bg-[var(--color-secondary-container)]/30 border-2 border-[var(--color-secondary-fixed)] shadow-[0_0_15px_rgba(216,226,255,0.2)]' : 'bg-[var(--color-surface-container)] border border-primary/10'}`}>
                   <p className="text-outline text-xs uppercase tracking-widest text-[var(--color-secondary-fixed)] font-bold">Predicted Rank</p>
                   <p className="text-4xl font-bold font-metrics-num text-[var(--color-secondary-fixed)]">{currentStatus.predicted_rank.toFixed(0)}</p>
                   {currentStatus.is_best_predicted && <span className="text-[10px] text-white mt-2 block font-extrabold tracking-widest">XAI PRIMARY RECOMMENDATION</span>}
                 </div>
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest text-rose-400">Atmospheric Rain Rate</p>
                   <p className="text-2xl font-bold font-metrics-num text-rose-400">{currentStatus.rain_rate_mmh.toFixed(2)} mm/h</p>
                 </div>
                 <div>
                   <p className="text-outline text-xs uppercase tracking-widest text-[#22d3ee]">Slant Range</p>
                   <p className="text-2xl font-bold font-metrics-num text-[#22d3ee]">{currentStatus.slant_range_km.toFixed(2)} km</p>
                 </div>
                 <div className="mt-4 pt-4 border-t border-primary/20">
                    <p className="text-outline text-xs mt-2 text-justify">
                      The XGBoost Ranker observes the incoming trajectory and rain vectors to calculate optimal ranking relative to the rest of the pass.
                    </p>
                 </div>
               </div>
             ) : (
               <div className="flex-1 flex flex-col items-center justify-center text-outline min-h-[300px]">
                 <Activity className="w-10 h-10 mb-4 opacity-50" />
                 <p className="uppercase tracking-widest text-sm font-bold opacity-70">Awaiting Simulation</p>
                 <p className="text-xs mt-2 w-2/3 text-center opacity-60">Press 'Start Playback' to stream historical test pass data.</p>
               </div>
             )}
          </div>
        </div>
      </div>
    </div>
  );
}
