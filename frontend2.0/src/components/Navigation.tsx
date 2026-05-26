"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function SideNav() {
  const pathname = usePathname();

  const links = [
    { name: "Global Tracker", href: "/", icon: "globe_asia", status: "LINK: 98%", fill: "w-[98%]", color: "bg-secondary", activeColor: "bg-[#5de6ff]" },
    { name: "Simulator", href: "/simulator", icon: "timeline", status: "CPU: 42%", fill: "w-[42%]", color: "bg-on-surface-variant/20" },
    { name: "Analytics", href: "/statistics", icon: "monitoring", status: "NET: 1.2GB/s", fill: "w-[20%]", color: "bg-on-surface-variant/20" },
  ];

  return (
    <nav className="fixed left-0 top-0 h-full flex flex-col z-50 w-64 border-r border-glass-border bg-glass-surface backdrop-blur-2xl command-strip">
      <div className="p-6 h-16 flex items-center border-b border-glass-border bg-space-slate-dark/40">
        <h2 className="font-display-xl text-headline-md text-secondary tracking-tighter leading-none flex items-center gap-2">
          <span className="material-symbols-outlined text-secondary">radar</span>
          OrbiQT
        </h2>
      </div>
      <div className="p-4">
        <button className="w-full tactical-trigger bg-transparent border-2 border-secondary/50 text-secondary font-label-mono text-label-mono py-3 rounded-lg hover:bg-secondary hover:text-on-secondary transition-all duration-300 group flex items-center justify-center gap-2 cursor-pointer">
          <span className="material-symbols-outlined text-sm group-hover:animate-spin">add_circle</span>
          NEW SCHEDULE
        </button>
      </div>
      <div className="flex-grow flex flex-col">
        <div className="px-4 py-2 opacity-40">
          <span className="font-label-mono text-[10px] uppercase tracking-[0.2em] text-on-surface">System Navigation</span>
        </div>
        <ul className="flex flex-col space-y-1">
          {links.map((link) => {
            const isActive = pathname === link.href;
            return (
              <li key={link.href}>
                <Link
                  href={link.href}
                  className={`group flex flex-col px-6 py-4 transition-all ${
                    isActive ? "border-r-4 border-secondary bg-secondary/5 hover:bg-secondary/10" : "hover:bg-surface-variant/30"
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <div className={`flex items-center gap-3 font-label-mono text-label-mono ${isActive ? "text-secondary" : "text-on-surface-variant group-hover:text-primary"}`}>
                      <span className="material-symbols-outlined" style={{ fontVariationSettings: isActive ? "'FILL' 1" : "'FILL' 0" }}>
                        {link.icon}
                      </span>
                      {link.name}
                    </div>
                    <span className={`text-[10px] font-label-mono ${isActive ? "text-secondary/60" : "text-on-surface-variant/40"}`}>
                      {link.status}
                    </span>
                  </div>
                  <div className="system-bar">
                    <div className={`system-bar-fill ${link.fill} ${isActive ? (link.activeColor || "bg-[#5de6ff]") : link.color}`}></div>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
      <div className="mt-auto border-t border-glass-border p-2 bg-space-slate-dark/20">
        <a className="flex items-center gap-3 px-4 py-3 font-label-mono text-label-mono text-on-surface-variant hover:text-primary hover:bg-surface-variant/30 transition-all rounded" href="#">
          <span className="material-symbols-outlined text-lg" style={{ fontVariationSettings: "'FILL' 0" }}>settings</span>
          Settings
        </a>
        <a className="flex items-center gap-3 px-4 py-3 font-label-mono text-label-mono text-on-surface-variant hover:text-primary hover:bg-surface-variant/30 transition-all rounded" href="#">
          <span className="material-symbols-outlined text-lg" style={{ fontVariationSettings: "'FILL' 0" }}>help</span>
          Support
        </a>
      </div>
    </nav>
  );
}

export function TopNav() {
  const [time, setTime] = React.useState<Date | null>(null);

  React.useEffect(() => {
    setTime(new Date());
    const timer = setInterval(() => setTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <header className="fixed top-0 right-0 left-0 flex justify-between items-center px-8 z-40 h-16 glass-bridge backdrop-blur-xl">
      <div className="flex items-center gap-12 pl-64">
        <div className="flex flex-col">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-success-emerald pulse-dot"></span>
            <span className="font-label-mono text-label-mono text-secondary uppercase tracking-widest">SYSTEM UPLINK | NOMINAL</span>
          </div>
          <div className="font-label-mono text-[10px] text-on-surface-variant opacity-60">MISSION PHASE: ACTIVE_TRACKING</div>
        </div>
        <nav className="hidden lg:flex gap-8 items-center h-full">
          <a className="font-label-mono text-label-mono text-secondary border-b-2 border-secondary pb-1 h-12 flex items-center" href="#">Live</a>
          <a className="font-label-mono text-label-mono text-on-surface-variant hover:text-signal-cyan transition-colors h-12 flex items-center" href="#">Forecast</a>
          <a className="font-label-mono text-label-mono text-on-surface-variant hover:text-signal-cyan transition-colors h-12 flex items-center" href="#">Archive</a>
        </nav>
      </div>
      <div className="flex items-center gap-8">
        <div className="text-right h-10 flex flex-col justify-center">
          {time ? (
            <>
              <div className="font-metrics-num text-lg leading-tight text-secondary">
                {time.toISOString().substring(11, 19)} <span className="text-xs">UTC</span>
              </div>
              <div className="font-label-mono text-[10px] text-on-surface-variant uppercase">
                {time.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}
              </div>
            </>
          ) : (
            <div className="w-24"></div>
          )}
        </div>
        <div className="flex gap-4 border-l border-glass-border pl-6 text-secondary">
          <button className="relative cursor-pointer hover:text-signal-cyan transition-colors">
            <span className="material-symbols-outlined" style={{ fontVariationSettings: "'FILL' 0" }}>notifications</span>
            <span className="absolute -top-1 -right-1 w-2 h-2 bg-error-rose rounded-full"></span>
          </button>
          <button className="cursor-pointer hover:text-signal-cyan transition-colors">
            <span className="material-symbols-outlined" style={{ fontVariationSettings: "'FILL' 0" }}>terminal</span>
          </button>
        </div>
        <div className="flex items-center gap-3">
          <button className="bg-secondary text-on-secondary font-label-mono text-label-mono px-5 py-2 rounded glow-sm transition-all font-bold tracking-tighter cursor-pointer">EXECUTE MISSION</button>
        </div>
      </div>
    </header>
  );
}
