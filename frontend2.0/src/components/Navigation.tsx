"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Globe, BarChart2, PlayCircle } from 'lucide-react';

export function SideNav() {
  const pathname = usePathname();

  const links = [
    { name: "Live 3D Tracker", href: "/", icon: <Globe className="w-5 h-5" /> },
    { name: "Transmission Analytics", href: "/statistics", icon: <BarChart2 className="w-5 h-5" /> },
    { name: "Continuous Simulator", href: "/simulator", icon: <PlayCircle className="w-5 h-5" /> },
  ];

  return (
    <nav className="flex flex-col fixed left-0 top-[72px] h-[calc(100vh-72px)] z-40 bg-slate-950/80 backdrop-blur-md w-64 border-r border-cyan-500/20 shadow-[0_0_20px_rgba(34,211,238,0.1)]">
      <div className="p-md flex flex-col items-center border-b border-cyan-500/20 mb-sm">
        <div className="w-16 h-16 rounded-full bg-surface-container flex items-center justify-center mb-xs border border-primary/30 glow-active">
          <span className="material-symbols-outlined text-primary text-3xl" style={{ fontVariationSettings: "'FILL' 1" }}>
            satellite_alt
          </span>
        </div>
        <h1 className="text-cyan-400 font-black tracking-tighter text-xl text-center">SATELLITE XAI</h1>
        <p className="text-on-surface-variant text-label-mono mt-base">Orbital Command</p>
      </div>
      <ul className="flex flex-col flex-grow px-sm gap-xs mt-sm">
        {links.map((link) => {
          const isActive = pathname === link.href;
          return (
            <li key={link.href}>
              <Link
                href={link.href}
                className={`flex items-center gap-sm px-md py-sm rounded-lg transition-all duration-300 active:scale-95 ${
                  isActive
                    ? "bg-cyan-500/10 text-cyan-400 border-r-2 border-cyan-400 shadow-[0_0_10px_rgba(34,211,238,0.2)]"
                    : "text-slate-500 hover:text-slate-300 hover:bg-slate-900/50"
                }`}
              >
                {link.icon}
                <span className="font-['Space_Grotesk'] tracking-wider uppercase text-xs font-semibold">
                  {link.name}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
      <div className="p-sm mt-auto">
        <button className="w-full py-sm rounded-DEFAULT glass-button text-primary text-label-mono uppercase tracking-widest transition-all duration-300 active:scale-95">
          Launch Mission
        </button>
      </div>
    </nav>
  );
}

export function TopNav() {
  return (
    <header className="flex items-center px-6 h-[72px] bg-slate-950/40 backdrop-blur-xl border-b border-cyan-500/20 shadow-none fixed top-0 left-0 right-0 w-full z-50">
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-primary pulse-dot"></span>
          <span className="text-label-mono text-primary uppercase font-bold tracking-wider">Sys: Live</span>
        </div>
        <div className="h-6 w-px bg-cyan-500/20"></div>
        <nav className="flex gap-6">
          <a className="text-cyan-400 font-bold border-b-2 border-cyan-400 pb-1 hover:text-cyan-300 hover:shadow-[0_0_8px_rgba(34,211,238,0.3)] transition-all cursor-pointer font-['Space_Grotesk'] text-sm tracking-tight" href="#">
            Telemetry
          </a>
        </nav>
      </div>
      
      <div className="flex gap-3 items-center ml-auto">
        <button className="text-slate-400 hover:text-cyan-300 transition-colors p-2 rounded-full hover:bg-slate-800">
          <span className="material-symbols-outlined">notifications_active</span>
        </button>
        <button className="text-slate-400 hover:text-cyan-300 transition-colors p-2 rounded-full hover:bg-slate-800">
          <span className="material-symbols-outlined">settings</span>
        </button>
        <button className="text-slate-400 hover:text-cyan-300 transition-colors p-2 rounded-full hover:bg-slate-800">
          <span className="material-symbols-outlined">account_circle</span>
        </button>
      </div>
    </header>
  );
}
