import Link from 'next/link';
import { Globe, BarChart2, PlayCircle } from 'lucide-react';

export default function Navigation() {
  return (
    <nav className="flex flex-wrap items-center gap-6 mb-8 border-b border-slate-800 pb-4">
      <Link href="/" className="flex items-center gap-2 text-slate-300 hover:text-indigo-400 transition-colors font-semibold">
        <Globe className="w-5 h-5" /> 
        Live 3D Tracker
      </Link>
      <Link href="/statistics" className="flex items-center gap-2 text-slate-300 hover:text-indigo-400 transition-colors font-semibold">
        <BarChart2 className="w-5 h-5" /> 
        Transmission Analytics
      </Link>
      <Link href="/simulator" className="flex items-center gap-2 text-slate-300 hover:text-indigo-400 transition-colors font-semibold">
        <PlayCircle className="w-5 h-5" /> 
        Continuous Simulator
      </Link>
    </nav>
  );
}
