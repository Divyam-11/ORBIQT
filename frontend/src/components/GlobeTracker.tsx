"use client";
import dynamic from 'next/dynamic';

const GlobeInner = dynamic(() => import('./GlobeInner'), { ssr: false });

export default function GlobeTracker() {
  return <GlobeInner />;
}
