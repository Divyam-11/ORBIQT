import Navigation from '@/components/Navigation';
import GlobeTracker from '@/components/GlobeTracker';
import { Target, HardDrive, RadioReceiver } from 'lucide-react';

export default function Home() {
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 p-6 md:p-10 font-sans">
      <header className="mb-6">
        <h1 className="text-4xl font-bold bg-gradient-to-r from-blue-400 to-indigo-500 bg-clip-text text-transparent mb-2">
          OrbiQT Live Command
        </h1>
        <p className="text-slate-400">Real-Time Global Tracking & Payload Scheduling</p>
      </header>
      
      <Navigation />
      
      <div className="flex flex-col xl:flex-row gap-6 h-[75vh]">
        <div className="flex-1 rounded-2xl overflow-hidden border border-slate-800 shadow-xl relative min-h-[500px]">
          <GlobeTracker />
        </div>
        
        <div className="w-full xl:w-96 bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col overflow-y-auto">
          <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
            <Target className="w-5 h-5 text-indigo-400" />
            Payload Analytics
          </h2>
          <p className="text-sm text-slate-400 mb-8">
            Sentinel-1 active tracking established. Orbiting in Low Earth Orbit (LEO) at approximately 700km altitude. Use the Transmission Analytics dashboard to calculate XAI Best Time Instances for payload downloads below:
          </p>
          
          <div className="space-y-4">
            <div className="bg-slate-950 p-4 rounded-xl border border-slate-800">
              <div className="flex items-center gap-2 mb-2">
                <RadioReceiver className="w-4 h-4 text-emerald-400" />
                <h3 className="font-semibold text-emerald-100">Telemetry (1 min)</h3>
              </div>
              <p className="text-xs text-slate-500">Requires 1 minute of optimal contiguous SNR.</p>
            </div>
            
            <div className="bg-slate-950 p-4 rounded-xl border border-slate-800">
              <div className="flex items-center gap-2 mb-2">
                <HardDrive className="w-4 h-4 text-blue-400" />
                <h3 className="font-semibold text-blue-100">Imagery Dump (3 min)</h3>
              </div>
              <p className="text-xs text-slate-500">Requires 3 minutes of optimal contiguous SNR.</p>
            </div>
            
            <div className="bg-slate-950 p-4 rounded-xl border border-slate-800">
              <div className="flex items-center gap-2 mb-2">
                <Database className="w-4 h-4 text-purple-400" />
                <h3 className="font-semibold text-purple-100">Full SAR Payload (5 min)</h3>
              </div>
              <p className="text-xs text-slate-500">Requires 5 minutes of optimal contiguous SNR.</p>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}

// Quick component shim for lucide icon
function Database(props: any) {
  return (
    <svg
      {...props}
      xmlns="http://www.w3.org/2000/svg"
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <ellipse cx="12" cy="5" rx="9" ry="3" />
      <path d="M3 5V19A9 3 0 0 0 21 19V5" />
      <path d="M3 12A9 3 0 0 0 21 12" />
    </svg>
  );
}
