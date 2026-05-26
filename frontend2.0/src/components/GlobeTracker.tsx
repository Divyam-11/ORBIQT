"use client";
import dynamic from 'next/dynamic';

const GlobeInner = dynamic(() => import('./GlobeInner'), { ssr: false });

export default function GlobeTracker({ config, onData }: { config?: any, onData?: (data: any) => void }) {
  return <GlobeInner config={config} onData={onData} />;
}
