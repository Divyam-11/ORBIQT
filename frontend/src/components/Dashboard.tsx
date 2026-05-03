"use client";

import React, { useState } from 'react';
import { 
  ResponsiveContainer, ComposedChart, Line, Bar, XAxis, YAxis, CartesianGrid, 
  Tooltip, Legend, ReferenceLine, BarChart, Cell, ReferenceArea
} from 'recharts';
import { Radio, Zap, Activity, ShieldCheck, Target, Database } from 'lucide-react';
import Navigation from '@/components/Navigation';
import ReactMarkdown from 'react-markdown';

export default function Dashboard() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const triggerSimulation = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetch('http://localhost:8000/simulate-pass');
      if (!res.ok) throw new Error('API Error');
      const json = await res.json();
      if (json.error) throw new Error(json.error);
      setData(json);
    } catch (err: any) {
      setError(err.message || 'Failed to connect to backend.');
    }
    setLoading(false);
  };

  const currentBtiScore = data?.best_time_instance?.rank_score || 0;
  const windows = data?.payload_windows;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6 md:p-10 font-sans">
      <header className="mb-6">
        <h1 className="text-4xl font-bold bg-gradient-to-r from-blue-400 to-indigo-500 bg-clip-text text-transparent mb-2">
          OrbiQT Live Command
        </h1>
        <p className="text-slate-400">Real-Time Global Tracking & Payload Scheduling</p>
      </header>
      
      <Navigation />
      
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-10 pb-6 border-b border-slate-800">
        <div>
          <h2 className="text-2xl font-bold text-white mb-1">Transmission Analytics</h2>
          <p className="text-slate-400">Calculate Next Available Ground-Station Window</p>
        </div>
        
        <div className="mt-6 md:mt-0 flex gap-4">
          <button 
            onClick={triggerSimulation}
            disabled={loading}
            className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white px-6 py-3 rounded-lg font-semibold transition-all disabled:opacity-50 shadow-[0_0_15px_rgba(79,70,229,0.3)] hover:shadow-[0_0_25px_rgba(79,70,229,0.5)]"
          >
            {loading ? <Activity className="animate-spin w-5 h-5" /> : <Database className="w-5 h-5" />}
            {loading ? 'Finding Next Pass...' : 'Calculate Best Payloads'}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-900/50 border border-red-500 text-red-200 px-6 py-4 rounded-xl mb-8 flex items-center gap-3">
          <Zap className="w-6 h-6 text-red-400" />
          <p>{error}</p>
        </div>
      )}

      {!data && !loading && !error && (
        <div className="flex flex-col items-center justify-center p-20 border-2 border-dashed border-slate-800 rounded-2xl text-slate-500">
          <Radio className="w-16 h-16 mb-4 opacity-50" />
          <h2 className="text-xl font-semibold mb-2">Awaiting Computation</h2>
          <p>Click "Calculate Best Payloads" to fetch real telemetry for the next orbital pass.</p>
        </div>
      )}

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          
          {/* Main Dual-Axis Chart */}
          <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl relative overflow-hidden">
            <h3 className="text-xl font-bold mb-6 flex items-center gap-2">
              <Activity className="w-5 h-5 text-indigo-400" /> 
              Telemetry Pass Window ({data.pass_id})
            </h3>
            
            <div className="h-[400px]">
              <ResponsiveContainer width="100%" height="100%" minHeight={400}>
                <ComposedChart data={data.pass_data} margin={{ top: 20, right: 20, left: -20, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" vertical={false} />
                  
                  <XAxis 
                    dataKey="minute_offset" 
                    tickFormatter={(val) => `+${val}m`} 
                    stroke="#94a3b8" 
                    tickLine={false} 
                    axisLine={false} 
                  />
                  
                  <YAxis 
                    yAxisId="left" 
                    stroke="#94a3b8" 
                    tickFormatter={(val) => `${val}°`} 
                    tickLine={false} 
                    axisLine={false}
                    domain={['dataMin', 'dataMax']}
                  />
                  
                  <YAxis 
                    yAxisId="right" 
                    orientation="right" 
                    stroke="#94a3b8" 
                    tickFormatter={(val) => `${val}`} 
                    tickLine={false} 
                    axisLine={false}
                  />
                  
                  <Tooltip 
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '8px' }}
                    itemStyle={{ color: '#e2e8f0' }}
                    labelFormatter={(label) => `Minute +${label}`}
                  />
                  
                  <Legend wrapperStyle={{ paddingTop: '20px' }} />

                  {/* Highlight Contiguous Window (e.g. Imagery 3 min) */}
                  {windows?.imagery_3min && !windows.imagery_3min.error && (
                    <ReferenceArea 
                      yAxisId="left"
                      x1={windows.imagery_3min.start_minute_offset} 
                      x2={windows.imagery_3min.start_minute_offset + windows.imagery_3min.duration_mins - 1} 
                      fill="#818cf8" 
                      fillOpacity={0.2} 
                      strokeOpacity={0}
                    />
                  )}

                  {/* AI Selected Best Time Instance Highlight for backwards compatible telemetry */}
                  <ReferenceLine 
                    yAxisId="left" 
                    x={data.best_time_instance.minute_offset} 
                    stroke="#10b981" 
                    strokeDasharray="3 3" 
                    strokeWidth={2}
                  />

                  {/* Graph Data */}
                  <Bar yAxisId="right" dataKey="rain_rate_mmh" name="Rain Rate" fill="#0ea5e9" opacity={0.7} radius={[4, 4, 0, 0]} />
                  <Line 
                    yAxisId="left" 
                    type="monotone" 
                    dataKey="elevation_deg" 
                    name="Elevation" 
                    stroke="#818cf8" 
                    strokeWidth={4} 
                    dot={{ fill: '#818cf8', strokeWidth: 2, r: 4 }} 
                    activeDot={{ r: 8, fill: '#10b981', stroke: '#fff' }}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            
            <div className="mt-4 grid grid-cols-3 gap-4 border-t border-slate-800 pt-6">
               <div className="bg-slate-950 p-4 rounded-xl border border-emerald-900 border-l-4 border-l-emerald-500">
                  <p className="text-xs text-slate-400 mb-1">Telemetry (1 min)</p>
                  <p className="font-bold text-emerald-400 text-lg">M +{windows?.telemetry_1min?.start_minute_offset || 0}</p>
               </div>
               <div className="bg-slate-950 p-4 rounded-xl border border-blue-900 border-l-4 border-l-blue-500">
                  <p className="text-xs text-slate-400 mb-1">Imagery Dump (3 min)</p>
                  <p className="font-bold text-blue-400 text-lg">M +{windows?.imagery_3min?.start_minute_offset || 0}</p>
               </div>
               <div className="bg-slate-950 p-4 rounded-xl border border-purple-900 border-l-4 border-l-purple-500">
                  <p className="text-xs text-slate-400 mb-1">SAR Payload (5 min)</p>
                  <p className="font-bold text-purple-400 text-lg">M +{windows?.sar_5min?.start_minute_offset || 0}</p>
               </div>
            </div>
          </div>

          {/* XAI SHAP Receipt Panel */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col">
            <h3 className="text-xl font-bold mb-2 flex items-center gap-2">
              <Target className="w-5 h-5 text-emerald-400" /> 
              XAI Explainer
            </h3>
            <p className="text-slate-400 text-sm mb-6 pb-4 border-b border-slate-800">
              Why the AI dynamically prioritized the exact starting Minute M+{data.best_time_instance.minute_offset} for transmission sequences.
            </p>

            <div className="flex-1 h-[300px]">
              <ResponsiveContainer width="100%" height="100%" minHeight={300}>
                <BarChart data={data.shap_receipt.additive_contributions} layout="vertical" margin={{ top: 0, right: 30, left: 10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" horizontal={true} vertical={false} />
                  <XAxis type="number" stroke="#94a3b8" />
                  <YAxis dataKey="name" type="category" width={100} stroke="#94a3b8" fontSize={11} tickFormatter={(val) => val.split('_')[0]} />
                  <Tooltip 
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '8px' }}
                    formatter={(value: any, name: any, props: any) => [
                      `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(3)} (Actual: ${props.payload.actual_value})`, 
                      'SHAP Impact'
                    ]}
                  />
                  <Bar dataKey="contribution" radius={[0, 4, 4, 0]}>
                    {data.shap_receipt.additive_contributions.map((entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={entry.contribution >= 0 ? '#10b981' : '#ef4444'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            
            {data.shap_receipt.llm_explanation && (
              <div className="mt-4 p-4 bg-indigo-900/20 rounded-lg border border-indigo-500/30">
                <h4 className="text-sm font-semibold text-indigo-400 mb-2 flex items-center gap-2">
                  <Zap className="w-4 h-4" /> AI Analysis
                </h4>
                <div className="text-sm text-slate-300 leading-relaxed space-y-2">
                  <ReactMarkdown 
                    components={{
                      strong: ({node, ...props}) => <strong className="text-indigo-300 font-semibold" {...props} />,
                      ul: ({node, ...props}) => <ul className="list-disc pl-5 mt-2 mb-2" {...props} />,
                      ol: ({node, ...props}) => <ol className="list-decimal pl-5 mt-2 mb-2" {...props} />,
                      li: ({node, ...props}) => <li className="mb-1" {...props} />,
                      p: ({node, ...props}) => <p className="mb-2 last:mb-0" {...props} />
                    }}
                  >
                    {data.shap_receipt.llm_explanation}
                  </ReactMarkdown>
                </div>
              </div>
            )}

            <div className="mt-4 p-4 bg-slate-950 rounded-lg text-xs font-mono text-slate-400 border border-slate-800">
              <div className="flex justify-between mb-1">
                <span>FastAPI Inference Ops</span> <span className="text-emerald-400">{data.latency_ms}ms</span>
              </div>
              <div className="flex justify-between mb-1">
                <span>Model Rank Value</span> <span className="text-emerald-400">{currentBtiScore.toFixed(3)}</span>
              </div>
              <div className="flex justify-between">
                <span>Optimal Launch</span> <span className="text-indigo-400">{data.best_time_instance.timestamp}</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
