import GlobeTracker from '@/components/GlobeTracker';
import { Target, HardDrive, RadioReceiver } from 'lucide-react';

export default function Home() {
  return (
    <div className="h-full flex flex-col font-body-md">
      <header className="mb-6">
        <h1 className="text-display-xl font-bold text-primary mb-2 tracking-tighter">
          OrbiQT Live Command
        </h1>
        <p className="text-outline text-body-lg">Real-Time Global Tracking & Payload Scheduling</p>
      </header>
      
      <div className="flex flex-col xl:flex-row gap-6 h-[75vh]">
        <div className="flex-1 rounded-2xl overflow-hidden glass-card relative min-h-[500px]">
          <GlobeTracker />
        </div>
        
        <div className="w-full xl:w-96 glass-card rounded-2xl p-6 flex flex-col overflow-y-auto">
          <h2 className="text-xl font-bold mb-4 flex items-center gap-2 text-[var(--color-secondary-fixed)]">
            <Target className="w-5 h-5" />
            Payload Analytics
          </h2>
          <p className="text-sm text-outline mb-8">
            Sentinel-1 active tracking established. Orbiting in Low Earth Orbit (LEO) at approximately 700km altitude. Use the Transmission Analytics dashboard to calculate XAI Best Time Instances for payload downloads below:
          </p>
          
          <div className="space-y-4">
            <div className="bg-[var(--color-surface-container)] p-4 rounded-xl border border-primary/20">
              <div className="flex items-center gap-2 mb-2">
                <RadioReceiver className="w-4 h-4 text-primary" />
                <h3 className="font-semibold text-primary">Telemetry (1 min)</h3>
              </div>
              <p className="text-xs text-outline">Requires 1 minute of optimal contiguous SNR.</p>
            </div>
            
            <div className="bg-[var(--color-surface-container)] p-4 rounded-xl border border-[var(--color-secondary-fixed)]/20">
              <div className="flex items-center gap-2 mb-2">
                <HardDrive className="w-4 h-4 text-[var(--color-secondary-fixed)]" />
                <h3 className="font-semibold text-[var(--color-secondary-fixed)]">Imagery Dump (3 min)</h3>
              </div>
              <p className="text-xs text-outline">Requires 3 minutes of optimal contiguous SNR.</p>
            </div>
            
            <div className="bg-[var(--color-surface-container)] p-4 rounded-xl border border-purple-500/20">
              <div className="flex items-center gap-2 mb-2">
                <Database className="w-4 h-4 text-purple-400" />
                <h3 className="font-semibold text-purple-400">Full SAR Payload (5 min)</h3>
              </div>
              <p className="text-xs text-outline">Requires 5 minutes of optimal contiguous SNR.</p>
            </div>
          </div>
        </div>
      </div>
    </div>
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
