"use client";

import React, { useState } from 'react';
import { 
  ResponsiveContainer, ComposedChart, Line, Bar, XAxis, YAxis, CartesianGrid, 
  Tooltip, Legend, ReferenceLine, BarChart, Cell, ReferenceArea
} from 'recharts';
import { Zap, Activity, Database, Target, Radio } from 'lucide-react';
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
    <div className="h-full flex flex-col font-body-md text-on-surface">
      <header className="mb-6">
        <h1 className="text-display-xl font-bold text-primary mb-2 tracking-tighter">
          OrbiQT Live Command
        </h1>
        <p className="text-outline text-body-lg">Real-Time Global Tracking & Payload Scheduling</p>
      </header>
      
      {/* Title & Actions Row */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-10 pb-6 border-b border-primary/20">
        <div>
          <h2 className="text-headline-lg font-bold text-on-surface mb-1">Transmission Analytics</h2>
          <p className="text-outline">Calculate Next Available Ground-Station Window</p>
        </div>
        
        <div className="mt-6 md:mt-0 flex gap-4">
          <button 
            onClick={triggerSimulation}
            disabled={loading}
            className="flex items-center gap-2 bg-[#2fd9f4] hover:bg-[#8aebff] text-[#001f25] px-6 py-3 rounded-lg font-bold transition-all disabled:opacity-50 shadow-[0_0_15px_rgba(47,217,244,0.4)] hover:shadow-[0_0_25px_rgba(47,217,244,0.6)] cursor-pointer"
          >
            {loading ? <Activity className="animate-spin w-5 h-5" /> : <Database className="w-5 h-5" />}
            {loading ? 'Finding Next Pass...' : 'Calculate Best Payloads'}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-900/30 border border-red-500/50 text-red-200 px-6 py-4 rounded-xl mb-8 flex items-center gap-3 glass-card">
          <Zap className="w-6 h-6 text-red-400" />
          <p>{error}</p>
        </div>
      )}

      {!data && !loading && !error && (
        <div className="flex flex-col items-center justify-center p-20 border-2 border-dashed border-primary/20 rounded-2xl text-outline glass-card">
          <Radio className="w-16 h-16 mb-4 opacity-50 text-primary" />
          <h2 className="text-xl font-semibold mb-2 text-primary">Awaiting Computation</h2>
          <p>Click "Calculate Best Payloads" to fetch real telemetry for the next orbital pass.</p>
        </div>
      )}

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          
          {/* Main Dual-Axis Chart */}
          <div className="lg:col-span-2 glass-card rounded-2xl p-6 relative overflow-hidden">
            <h3 className="text-xl font-bold mb-6 flex items-center gap-2 text-primary">
              <Activity className="w-5 h-5" /> 
              Telemetry Pass Window ({data.pass_id})
            </h3>
            
            <div className="h-[400px]">
              <ResponsiveContainer width="100%" height="100%" minHeight={400}>
                <ComposedChart data={data.pass_data} margin={{ top: 20, right: 20, left: -20, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" vertical={false} />
                  
                  <XAxis 
                    dataKey="minute_offset" 
                    tickFormatter={(val) => `+${val}m`} 
                    stroke="var(--color-outline)" 
                    tickLine={false} 
                    axisLine={false} 
                  />
                  
                  <YAxis 
                    yAxisId="left" 
                    stroke="var(--color-outline)" 
                    tickFormatter={(val) => `${val}°`} 
                    tickLine={false} 
                    axisLine={false}
                    domain={['dataMin', 'dataMax']}
                  />
                  
                  <YAxis 
                    yAxisId="right" 
                    orientation="right" 
                    stroke="var(--color-outline)" 
                    tickFormatter={(val) => `${val}`} 
                    tickLine={false} 
                    axisLine={false}
                  />
                  
                  <Tooltip 
                    contentStyle={{ backgroundColor: 'var(--color-surface-container-high)', borderColor: 'var(--color-primary)', borderRadius: '8px', color: 'var(--color-on-surface)' }}
                    itemStyle={{ color: 'var(--color-on-surface)' }}
                    labelFormatter={(label) => `Minute +${label}`}
                  />
                  
                  <Legend wrapperStyle={{ paddingTop: '20px' }} />

                  {/* Highlight Contiguous Window (e.g. Imagery 3 min) */}
                  {windows?.imagery_3min && !windows.imagery_3min.error && (
                    <ReferenceArea 
                      yAxisId="left"
                      x1={windows.imagery_3min.start_minute_offset} 
                      x2={windows.imagery_3min.start_minute_offset + windows.imagery_3min.duration_mins - 1} 
                      fill="var(--color-primary)" 
                      fillOpacity={0.2} 
                      strokeOpacity={0}
                    />
                  )}

                  {/* AI Selected Best Time Instance Highlight for backwards compatible telemetry */}
                  <ReferenceLine 
                    yAxisId="left" 
                    x={data.best_time_instance.minute_offset} 
                    stroke="var(--color-secondary-fixed)" 
                    strokeDasharray="3 3" 
                    strokeWidth={2}
                  />

                  {/* Graph Data */}
                  <Bar yAxisId="right" dataKey="rain_rate_mmh" name="Rain Rate" fill="var(--color-primary)" opacity={0.5} radius={[4, 4, 0, 0]} />
                  <Line 
                    yAxisId="left" 
                    type="monotone" 
                    dataKey="elevation_deg" 
                    name="Elevation" 
                    stroke="var(--color-primary)" 
                    strokeWidth={4} 
                    dot={{ fill: 'var(--color-surface-container-high)', strokeWidth: 2, stroke: 'var(--color-primary)', r: 4 }} 
                    activeDot={{ r: 8, fill: 'var(--color-secondary-fixed)', stroke: '#fff' }}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            
            <div className="mt-4 grid grid-cols-3 gap-4 border-t border-primary/20 pt-6">
               <div className="bg-[var(--color-surface-container-high)]/50 p-4 rounded-xl border border-primary/20 border-l-4 border-l-primary">
                  <p className="text-xs text-outline mb-1 font-label-mono">Telemetry (1 min)</p>
                  <p className="font-bold text-primary text-xl">M +{windows?.telemetry_1min?.start_minute_offset || 0}</p>
               </div>
               <div className="bg-[var(--color-surface-container-high)]/50 p-4 rounded-xl border border-[var(--color-secondary-fixed)]/20 border-l-4 border-l-[var(--color-secondary-fixed)]">
                  <p className="text-xs text-outline mb-1 font-label-mono">Imagery Dump (3 min)</p>
                  <p className="font-bold text-[var(--color-secondary-fixed)] text-xl">M +{windows?.imagery_3min?.start_minute_offset || 0}</p>
               </div>
               <div className="bg-[var(--color-surface-container-high)]/50 p-4 rounded-xl border border-purple-500/20 border-l-4 border-l-purple-500">
                  <p className="text-xs text-outline mb-1 font-label-mono">SAR Payload (5 min)</p>
                  <p className="font-bold text-purple-400 text-xl">M +{windows?.sar_5min?.start_minute_offset || 0}</p>
               </div>
            </div>
          </div>

          {/* XAI SHAP Receipt Panel */}
          <div className="glass-card rounded-2xl p-6 flex flex-col">
            <h3 className="text-xl font-bold mb-2 flex items-center gap-2 text-[var(--color-secondary-fixed)]">
              <Target className="w-5 h-5" /> 
              XAI Explainer
            </h3>
            <p className="text-outline text-sm mb-6 pb-4 border-b border-primary/20">
              Why the AI dynamically prioritized the exact starting Minute M+{data.best_time_instance.minute_offset} for transmission sequences.
            </p>

            <div className="flex-1 h-[300px]">
              <ResponsiveContainer width="100%" height="100%" minHeight={300}>
                <BarChart data={data.shap_receipt.additive_contributions} layout="vertical" margin={{ top: 0, right: 30, left: 10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" horizontal={true} vertical={false} />
                  <XAxis type="number" stroke="var(--color-outline)" />
                  <YAxis dataKey="name" type="category" width={100} stroke="var(--color-outline)" fontSize={11} tickFormatter={(val) => val.split('_')[0]} />
                  <Tooltip 
                    contentStyle={{ backgroundColor: 'var(--color-surface-container-high)', borderColor: 'var(--color-primary)', borderRadius: '8px', color: 'var(--color-on-surface)' }}
                    formatter={(value: any, name: any, props: any) => [
                      `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(3)} (Actual: ${props.payload.actual_value})`, 
                      'SHAP Impact'
                    ]}
                  />
                  <Bar dataKey="contribution" radius={[0, 4, 4, 0]}>
                    {data.shap_receipt.additive_contributions.map((entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={entry.contribution >= 0 ? 'var(--color-primary)' : 'var(--color-secondary-fixed)'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            
            {data.shap_receipt.llm_explanation && (
              <div className="mt-4 p-4 bg-primary/10 rounded-lg border border-primary/20">
                <h4 className="text-sm font-semibold text-primary mb-2 flex items-center gap-2">
                  <Zap className="w-4 h-4" /> AI Analysis
                </h4>
                <div className="text-sm text-on-surface/90 leading-relaxed space-y-2 max-h-[300px] overflow-y-auto pr-2 custom-scrollbar">
                  <ReactMarkdown 
                    components={{
                      strong: ({node, ...props}) => <strong className="text-primary font-bold" {...props} />,
                      ul: ({node, ...props}) => <ul className="list-disc ml-6 space-y-2 mt-3 mb-4 text-cyan-50" {...props} />,
                      ol: ({node, ...props}) => <ol className="list-decimal ml-6 space-y-2 mt-3 mb-4 text-cyan-50" {...props} />,
                      li: ({node, ...props}) => <li className="pl-2" {...props} />,
                      p: ({node, ...props}) => <p className="mb-3 last:mb-0 leading-relaxed text-sm text-cyan-100/90" {...props} />
                    }}
                  >
                    {data.shap_receipt.llm_explanation}
                  </ReactMarkdown>
                </div>
              </div>
            )}

            <div className="mt-4 p-4 bg-[var(--color-surface-container-highest)]/50 rounded-lg text-xs font-label-mono text-outline border border-primary/10">
              <div className="flex justify-between mb-1">
                <span>FastAPI Inference Ops</span> <span className="text-primary">{data.latency_ms}ms</span>
              </div>
              <div className="flex justify-between mb-1">
                <span>Model Rank Value</span> <span className="text-primary">{currentBtiScore.toFixed(3)}</span>
              </div>
              <div className="flex justify-between">
                <span>Optimal Launch</span> <span className="text-[var(--color-secondary-fixed)]">{data.best_time_instance.timestamp}</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
