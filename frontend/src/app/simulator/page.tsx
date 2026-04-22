"use client";
import Navigation from '@/components/Navigation';
import { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';
import { Play, Pause, RefreshCw, Activity } from 'lucide-react';

const CustomTooltip = ({ active, payload, label }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-[#0f172a] border border-[#334155] rounded-xl p-3 shadow-xl">
        <p className="mb-2 font-bold text-slate-200">{new Date(label).toLocaleString()}</p>
        {payload.map((entry: any, index: number) => {
           if (entry.dataKey === 'slant_range_km') return null; 
           return (
             <p key={index} style={{ color: entry.color }} className="text-sm font-mono">
               {entry.name} : {typeof entry.value === 'number' ? entry.value.toFixed(3) : entry.value}
             </p>
           );
        })}
        {data.slant_range_km && (
          <p className="text-sm font-mono text-emerald-400 mt-1 pt-1 border-t border-[#334155]">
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
    <main className="min-h-screen bg-slate-950 text-slate-100 p-6 md:p-10 font-sans">
      <header className="mb-6">
         <h1 className="text-4xl font-bold bg-gradient-to-r from-blue-400 to-indigo-500 bg-clip-text text-transparent mb-2">
          OrbiQT Continuous Simulator
        </h1>
        <p className="text-slate-400">Step-by-step Test Dataset Playback</p>
      </header>
      
      <Navigation />

      <div className="flex flex-col gap-6">
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold mb-1">Pass ID: {passId || "Loading..."}</h2>
            <p className="text-slate-400 text-sm">Simulating 1 minute of satellite flight per real-world second. (BLIND TEST SET)</p>
          </div>
          <div className="flex gap-4">
            <button 
              onClick={fetchRandomPass}
              className="flex items-center gap-2 px-4 py-2 hover:bg-slate-800 border border-slate-700 rounded-lg transition-colors"
            >
              <RefreshCw className="w-4 h-4 text-slate-300" /> <span className="hidden md:inline">Load New Pass</span>
            </button>
            <button 
              onClick={togglePlay}
              className={`flex items-center gap-2 px-6 py-2 rounded-lg font-bold shadow-stone-800 shadow-[0_0_15px_rgba(0,0,0,0.5)] transition-colors ${isPlaying ? 'bg-amber-600 hover:bg-amber-500 text-white' : 'bg-emerald-600 hover:bg-emerald-500 text-white'}`}
            >
              {isPlaying ? <><Pause className="w-4 h-4" /> Pause</> : <><Play className="w-4 h-4" /> Start Playback</>}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
          <div className="xl:col-span-3 bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl relative min-h-[500px]">
             <h3 className="font-semibold text-lg mb-4 flex items-center gap-2">
               <Activity className="w-5 h-5 text-indigo-400" />
               Signal to Noise vs AI Prediction Curve
             </h3>
             <div className="h-[400px] w-full mt-8">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={playbackData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis 
                       dataKey="timestamp" 
                       stroke="#64748b" 
                       tickFormatter={(tick) => new Date(tick).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}
                       minTickGap={30}
                    />
                    <YAxis yAxisId="left" stroke="#38bdf8" label={{ value: 'Target SNR (dB)', angle: -90, position: 'insideLeft', style: { fill: '#38bdf8' } }} />
                    <YAxis yAxisId="right" orientation="right" stroke="#e879f9" label={{ value: 'XAI Predicted Rank', angle: 90, position: 'insideRight', style: { fill: '#e879f9' } }} />
                    <Tooltip content={<CustomTooltip />} />
                    <Legend verticalAlign="top" height={36} wrapperStyle={{ top: -20, right: 0 }} />
                    
                    <Line yAxisId="left" type="stepAfter" dataKey="snr_db" stroke="#38bdf8" strokeWidth={3} dot={{ r: 4 }} activeDot={{ r: 8 }} name="True SNR (dB) Target" isAnimationActive={false} />
                    <Line yAxisId="right" type="stepAfter" dataKey="predicted_rank" stroke="#e879f9" strokeWidth={3} strokeDasharray="5 5" name="XGBoost Predicted Rank" isAnimationActive={false} />
                    <Line yAxisId="left" type="monotone" dataKey="rain_rate_mmh" stroke="#f43f5e" strokeWidth={2} dot={false} name="Rain Rate (mm/h)" isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
             </div>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col gap-4">
             <h3 className="font-semibold text-lg border-b border-slate-800 pb-2">
               {isSimulationComplete ? "Optimal Window Summary" : "Current Telemetry"}
             </h3>
             {isSimulationComplete && optimalMinute ? (
               <div className="space-y-4">
                 <div className="p-4 rounded-xl shadow-lg bg-indigo-900/40 border-2 border-fuchsia-500 shadow-fuchsia-900/50">
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-fuchsia-400 font-bold">XAI Optimal Rank</p>
                   <p className="text-4xl font-bold font-mono text-fuchsia-400">{optimalMinute.predicted_rank.toFixed(0)}</p>
                   <span className="text-[10px] text-fuchsia-200 mt-2 block font-extrabold tracking-widest">HIGHEST CONFIDENCE FOR PAYLOAD DUMP</span>
                 </div>
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-shadow">Best Transmission Time</p>
                   <p className="text-2xl font-mono text-white">{new Date(optimalMinute.timestamp).toLocaleTimeString()}</p>
                 </div>
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-sky-400">Target SNR Achievable</p>
                   <p className="text-3xl font-bold font-mono text-sky-400">{optimalMinute.snr_db.toFixed(2)} dB</p>
                 </div>
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-emerald-400">Slant Range at Peak</p>
                   <p className="text-2xl font-bold font-mono text-emerald-400">{optimalMinute.slant_range_km.toFixed(2)} km</p>
                 </div>
                 <button onClick={togglePlay} className="mt-6 w-full py-3 bg-emerald-600 hover:bg-emerald-500 rounded-lg font-bold text-white transition-colors flex items-center justify-center gap-2">
                    <RefreshCw className="w-5 h-5" /> Replay Simulation
                 </button>
               </div>
             ) : currentStatus ? (
               <div className="space-y-4">
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-shadow">Time</p>
                   <p className="text-xl font-mono">{new Date(currentStatus.timestamp).toLocaleTimeString()}</p>
                 </div>
                 <div className={`p-3 rounded-lg ${currentStatus.is_best_actual ? 'bg-sky-900/30 border border-sky-500' : ''}`}>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-sky-400">Target SNR</p>
                   <p className="text-3xl font-bold font-mono text-sky-400">{currentStatus.snr_db.toFixed(2)} dB</p>
                   {currentStatus.is_best_actual && <span className="text-xs text-sky-300 mt-1 block font-bold tracking-wide">TRUE PHYSICAL PEAK</span>}
                 </div>
                 <div className={`p-4 rounded-xl shadow-lg ${currentStatus.is_best_predicted ? 'bg-indigo-900/40 border-2 border-fuchsia-500 shadow-fuchsia-900/50' : 'bg-slate-800/50 border border-slate-700'}`}>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-fuchsia-400 font-bold">Predicted Rank</p>
                   <p className="text-4xl font-bold font-mono text-fuchsia-400">{currentStatus.predicted_rank.toFixed(0)}</p>
                   {currentStatus.is_best_predicted && <span className="text-[10px] text-fuchsia-200 mt-2 block font-extrabold tracking-widest">XAI PRIMARY RECOMMENDATION</span>}
                 </div>
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-rose-400">Atmospheric Rain Rate</p>
                   <p className="text-2xl font-bold font-mono text-rose-400">{currentStatus.rain_rate_mmh.toFixed(2)} mm/h</p>
                 </div>
                 <div>
                   <p className="text-slate-400 text-xs uppercase tracking-widest text-emerald-400">Slant Range</p>
                   <p className="text-2xl font-bold font-mono text-emerald-400">{currentStatus.slant_range_km.toFixed(2)} km</p>
                 </div>
                 <div className="mt-4 pt-4 border-t border-slate-800">
                    <p className="text-slate-500 text-xs mt-2 text-justify">
                      The XGBoost Ranker observes the incoming trajectory and rain vectors to calculate optimal ranking relative to the rest of the pass.
                    </p>
                 </div>
               </div>
             ) : (
               <div className="flex-1 flex flex-col items-center justify-center text-slate-500 min-h-[300px]">
                 <Activity className="w-10 h-10 mb-4 opacity-50" />
                 <p className="uppercase tracking-widest text-sm font-bold opacity-70">Awaiting Simulation</p>
                 <p className="text-xs mt-2 w-2/3 text-center opacity-60">Press 'Start Playback' to stream historical test pass data.</p>
               </div>
             )}
          </div>
        </div>
      </div>
    </main>
  );
}
