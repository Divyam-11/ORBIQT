"use client";

import React, { useState, useEffect } from 'react';
import { 
  ResponsiveContainer, ComposedChart, Line, Bar, XAxis, YAxis, CartesianGrid, 
  Tooltip, Legend, ReferenceLine, BarChart, Cell, ReferenceArea
} from 'recharts';
import ReactMarkdown from 'react-markdown';
import SatelliteAutocomplete from './SatelliteAutocomplete';

export default function Dashboard() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [selectedSatellite, setSelectedSatellite] = useState('SENTINEL-1A');
  const [satellitesList, setSatellitesList] = useState<string[]>([]);

  React.useEffect(() => {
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

  const triggerSimulation = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetch('http://localhost:8000/simulate-pass', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          satellite_name: selectedSatellite,
          lat: 30.3398,
          lon: 76.3869,
          elevation_m: 250.0,
          freq_ghz: 12.0
        })
      });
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
    <>
      <div className="flex justify-between items-end mb-8">
        <div>
          <h1 className="font-display-xl text-display-xl text-secondary tracking-tight mt-4">Transmission Analytics</h1>
          <p className="font-label-mono text-on-surface-variant uppercase tracking-[0.2em] mt-2 text-xs">Calculate Next Available Ground-Station Window</p>
        </div>
        <div className="flex items-center gap-4">
          <div className="flex flex-col gap-1">
            <label className="font-label-mono text-[10px] text-on-surface-variant uppercase">Target Satellite</label>
            <SatelliteAutocomplete 
              value={selectedSatellite} 
              onChange={(val) => setSelectedSatellite(val)} 
              className="w-48"
            />
          </div>
          <button 
            onClick={triggerSimulation}
            disabled={loading}
            className="flex items-center gap-2 border border-signal-cyan text-signal-cyan px-6 py-3 font-bold font-label-mono hover:bg-signal-cyan/10 transition-all cursor-pointer disabled:opacity-50 mt-4"
          >
            {loading ? (
              <span className="material-symbols-outlined text-lg animate-spin" style={{ fontVariationSettings: "'FILL' 0" }}>sync</span>
            ) : (
              <span className="material-symbols-outlined text-lg" style={{ fontVariationSettings: "'FILL' 0" }}>layers</span>
            )}
            {loading ? 'CALCULATING...' : 'CALCULATE BEST PAYLOADS'}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-error-rose/10 border border-error-rose/30 text-error-rose px-6 py-4 rounded-xl mb-8 flex items-center gap-3 glass-card">
          <span className="material-symbols-outlined">error</span>
          <p className="font-body-md">{error}</p>
        </div>
      )}

      {!data && !loading && !error && (
        <div className="flex flex-col items-center justify-center p-20 border-2 border-dashed border-signal-cyan/20 rounded-2xl text-on-surface-variant glass-card">
          <span className="material-symbols-outlined text-4xl mb-4 opacity-50 text-signal-cyan">satellite_alt</span>
          <h2 className="text-xl font-bold mb-2 text-signal-cyan font-headline-md">Awaiting Computation</h2>
          <p className="font-body-md">Click "Calculate Best Payloads" to fetch real telemetry for the next orbital pass.</p>
        </div>
      )}

      {data && (
        <div className="grid grid-cols-12 gap-6">
          <div className="col-span-12 lg:col-span-8 space-y-6">
            <div className="glass-card p-6 relative overflow-hidden rounded-xl">
              <div className="flex justify-between items-center mb-6 mt-2">
                <div className="flex items-center gap-3">
                  <span className="material-symbols-outlined text-signal-cyan" style={{ fontVariationSettings: "'FILL' 1" }}>analytics</span>
                  <h2 className="font-headline-md text-headline-md text-secondary">Telemetry Pass Window ({data.pass_id})</h2>
                </div>
              </div>
              
              <div className="h-[300px] w-full relative">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.pass_data} margin={{ top: 20, right: 20, left: -20, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(34,211,238,0.1)" vertical={false} />
                    
                    <XAxis 
                      dataKey="minute_offset" 
                      tickFormatter={(val) => `+${val}m`} 
                      stroke="var(--color-on-surface-variant)" 
                      tickLine={false} 
                      axisLine={false}
                      className="font-label-mono text-[10px]"
                    />
                    
                    <YAxis 
                      yAxisId="left" 
                      stroke="var(--color-on-surface-variant)" 
                      tickFormatter={(val) => `${val}°`} 
                      tickLine={false} 
                      axisLine={false}
                      domain={['dataMin', 'dataMax']}
                      className="font-label-mono text-[10px]"
                    />
                    
                    <YAxis 
                      yAxisId="right" 
                      orientation="right" 
                      stroke="var(--color-on-surface-variant)" 
                      tickFormatter={(val) => `${val}`} 
                      tickLine={false} 
                      axisLine={false}
                      className="font-label-mono text-[10px]"
                    />
                    
                    <Tooltip 
                      contentStyle={{ backgroundColor: 'var(--color-glass-surface)', borderColor: 'var(--color-signal-cyan)', borderRadius: '4px', color: 'var(--color-on-surface)' }}
                      itemStyle={{ color: 'var(--color-on-surface)' }}
                      labelFormatter={(label) => `Minute +${label}`}
                      labelStyle={{ fontFamily: 'Space Grotesk' }}
                    />
                    
                    <Legend wrapperStyle={{ paddingTop: '10px' }} />

                    {windows?.imagery_3min && !windows.imagery_3min.error && (
                      <ReferenceArea 
                        yAxisId="left"
                        x1={windows.imagery_3min.start_minute_offset} 
                        x2={windows.imagery_3min.start_minute_offset + windows.imagery_3min.duration_mins - 1} 
                        fill="var(--color-signal-cyan)" 
                        fillOpacity={0.15} 
                        strokeOpacity={0}
                      />
                    )}

                    <ReferenceLine 
                      yAxisId="left" 
                      x={data.best_time_instance.minute_offset} 
                      stroke="var(--color-signal-cyan)" 
                      strokeDasharray="4 4" 
                      strokeWidth={1}
                    />

                    <Bar yAxisId="right" dataKey="rain_rate_mmh" name="Rain Rate" fill="var(--color-secondary-container)" opacity={0.4} radius={[2, 2, 0, 0]} />
                    <Line 
                      yAxisId="left" 
                      type="monotone" 
                      dataKey="elevation_deg" 
                      name="Elevation" 
                      stroke="var(--color-signal-cyan)" 
                      strokeWidth={3} 
                      dot={{ fill: 'var(--color-space-slate-dark)', strokeWidth: 2, stroke: 'var(--color-signal-cyan)', r: 4 }} 
                      activeDot={{ r: 6, fill: 'var(--color-secondary)', stroke: '#fff' }}
                      className="chart-path"
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
            
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <div className="glass-card rounded-xl p-4 flex flex-col justify-between group hover:border-signal-cyan transition-all duration-300">
                <div className="flex justify-between items-start">
                  <div>
                    <span className="font-badge-cap text-badge-cap text-on-surface-variant">TELEMETRY (1 MIN)</span>
                    <div className="font-metrics-num text-metrics-num text-signal-cyan mt-1">M +{windows?.telemetry_1min?.start_minute_offset || 0}</div>
                  </div>
                  <div className="w-3 h-3 bg-signal-cyan rounded-full pulse-cyan"></div>
                </div>
                <div className="mt-4 h-1 w-full bg-surface-container-highest overflow-hidden">
                  <div className="h-full bg-signal-cyan w-3/4 shimmer"></div>
                </div>
              </div>

              <div className="glass-card rounded-xl p-4 flex flex-col justify-between group hover:border-signal-cyan transition-all duration-300 border-l-4 border-l-signal-cyan">
                <div className="flex justify-between items-start">
                  <div>
                    <span className="font-badge-cap text-badge-cap text-on-surface-variant">IMAGERY DUMP (3 MIN)</span>
                    <div className="font-metrics-num text-metrics-num text-signal-cyan mt-1">M +{windows?.imagery_3min?.start_minute_offset || 0}</div>
                  </div>
                  <div className="w-3 h-3 bg-signal-cyan rounded-full pulse-cyan"></div>
                </div>
                <div className="mt-4 h-1 w-full bg-surface-container-highest overflow-hidden">
                  <div className="h-full bg-signal-cyan w-1/2 shimmer"></div>
                </div>
              </div>

              <div className="glass-card rounded-xl p-4 flex flex-col justify-between group hover:border-signal-cyan transition-all duration-300">
                <div className="flex justify-between items-start">
                  <div>
                    <span className="font-badge-cap text-badge-cap text-on-surface-variant">SAR PAYLOAD (5 MIN)</span>
                    <div className="font-metrics-num text-metrics-num text-signal-cyan mt-1 text-on-surface-variant opacity-80">M +{windows?.sar_5min?.start_minute_offset || 0}</div>
                  </div>
                  <div className="w-3 h-3 bg-on-surface-variant/30 rounded-full"></div>
                </div>
                <div className="mt-4 h-1 w-full bg-surface-container-highest overflow-hidden">
                  <div className="h-full bg-on-surface-variant/30 w-1/4"></div>
                </div>
              </div>
            </div>

            <div className="glass-card rounded-xl px-6 py-4 flex flex-wrap justify-between items-center gap-6">
              <div className="flex flex-col">
                <span className="font-badge-cap text-badge-cap text-on-surface-variant">FASTAPI INFERENCE OPS</span>
                <span className="font-label-mono text-signal-cyan">{data.latency_ms}ms</span>
              </div>
              <div className="flex flex-col">
                <span className="font-badge-cap text-badge-cap text-on-surface-variant">MODEL RANK VALUE</span>
                <span className="font-label-mono text-signal-cyan">{currentBtiScore.toFixed(3)}</span>
              </div>
              <div className="flex flex-col">
                <span className="font-badge-cap text-badge-cap text-on-surface-variant">OPTIMAL LAUNCH</span>
                <span className="font-label-mono text-signal-cyan">{data.best_time_instance.timestamp}</span>
              </div>
              <div className="h-10 w-px bg-glass-border"></div>
              <div className="flex items-center gap-2">
                <div className="w-2 h-2 rounded-full bg-success-emerald shadow-[0_0_8px_#10b981]"></div>
                <span className="font-label-mono text-[10px] text-success-emerald uppercase">System Ready</span>
              </div>
            </div>
          </div>

          <div className="col-span-12 lg:col-span-4 space-y-6">
            <div className="glass-card rounded-xl h-full flex flex-col">
              <div className="p-6 border-b border-glass-border">
                <div className="flex items-center gap-3 mb-2 mt-2">
                  <span className="material-symbols-outlined text-signal-cyan" style={{ fontVariationSettings: "'FILL' 0" }}>psychology</span>
                  <h2 className="font-headline-md text-headline-md text-secondary">XAI Explainer</h2>
                </div>
                <p className="font-body-sm text-body-sm text-on-surface-variant">Why the AI dynamically prioritized the exact starting Minute M+{data.best_time_instance.minute_offset} for transmission sequences.</p>
              </div>
              <div className="p-6 flex-grow flex flex-col">
                
                <div className="h-[250px] mb-6">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.shap_receipt.additive_contributions} layout="vertical" margin={{ top: 0, right: 30, left: 10, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" horizontal={true} vertical={false} />
                      <XAxis type="number" stroke="var(--color-outline-variant)" className="font-label-mono text-[10px]" />
                      <YAxis dataKey="name" type="category" width={100} stroke="var(--color-on-surface-variant)" className="font-label-mono text-[10px]" tickFormatter={(val) => val.split('_')[0].toUpperCase()} />
                      <Tooltip 
                        contentStyle={{ backgroundColor: 'var(--color-glass-surface)', borderColor: 'var(--color-signal-cyan)', borderRadius: '4px', color: 'var(--color-on-surface)' }}
                        formatter={(value: any, name: any, props: any) => [
                          `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(3)} (Actual: ${props.payload.actual_value})`, 
                          'SHAP Impact'
                        ]}
                        labelStyle={{ fontFamily: 'Space Grotesk' }}
                      />
                      <Bar dataKey="contribution" radius={[0, 2, 2, 0]}>
                        {data.shap_receipt.additive_contributions.map((entry: any, index: number) => (
                          <Cell key={`cell-${index}`} fill={entry.contribution >= 0 ? 'var(--color-signal-cyan)' : 'var(--color-error-rose)'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {data.shap_receipt.llm_explanation && (
                  <div className="mt-auto p-4 bg-primary-container/5 border border-glass-border">
                    <div className="flex items-center gap-2 mb-3">
                      <span className="material-symbols-outlined text-signal-cyan text-sm">auto_awesome</span>
                      <span className="font-label-mono text-xs text-signal-cyan font-bold">AI Analysis Summary</span>
                    </div>
                    <div className="font-label-mono text-[11px] leading-relaxed overflow-y-auto max-h-[200px] pr-2 custom-scrollbar text-on-surface-variant space-y-2">
                      <ReactMarkdown 
                        components={{
                          strong: ({node, ...props}) => <strong className="text-secondary font-bold uppercase" {...props} />,
                          ul: ({node, ...props}) => <ul className="list-none space-y-2 mt-2 mb-2" {...props} />,
                          li: ({node, ...props}) => <li className="" {...props} />,
                          p: ({node, ...props}) => <p className="mb-2 last:mb-0" {...props} />
                        }}
                      >
                        {data.shap_receipt.llm_explanation}
                      </ReactMarkdown>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
