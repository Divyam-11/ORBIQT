"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function SideNav() {
  const pathname = usePathname();

  const links = [
    { name: "Global Tracker", href: "/", icon: "public" },
    { name: "Simulator", href: "/simulator", icon: "biotech" },
    { name: "Payloads", href: "/payloads", icon: "inventory_2" },
    { name: "Analytics", href: "/statistics", icon: "leaderboard" },
    { name: "AI Logs", href: "/ai-logs", icon: "psychology" },
  ];

  return (
    <aside className="fixed left-0 flex flex-col pb-8 z-40 backdrop-blur-lg border-glass-border w-64 shadow-xl top-24 bottom-6 left-6 rounded-3xl bg-white/5 border">
      <div className="px-6 mb-8 mt-4">
        <div className="font-label-mono text-signal-cyan text-xs tracking-widest">ORBIQT</div>
        <div className="font-label-mono text-on-surface-variant text-[10px] opacity-40 uppercase">Control Strip v4.0</div>
      </div>
      <nav className="flex-grow">
        {links.map((link) => {
          const isActive = pathname === link.href;
          return (
            <Link
              key={link.href}
              href={link.href}
              className={
                isActive
                  ? "bg-secondary-container/20 text-signal-cyan border-l-4 border-signal-cyan flex items-center gap-3 font-label-mono translate-x-1 transition-transform p-5 mx-2 rounded-2xl"
                  : "text-on-surface-variant flex items-center gap-3 hover:bg-white/5 font-label-mono transition-colors duration-200 p-5 mx-2 rounded-2xl"
              }
            >
              <span className="material-symbols-outlined text-xl">{link.icon}</span>
              <span className="">{link.name}</span>
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto">
        <div className="px-4 mb-4">
          <button className="w-full bg-error-rose/10 border border-error-rose/30 text-error-rose font-bold font-label-mono py-2 hover:bg-error-rose/20 transition-all text-xs">
            EMERGENCY SHUTDOWN
          </button>
        </div>
        <a className="text-on-surface-variant flex items-center gap-3 px-4 py-2 hover:bg-white/5 font-label-mono text-xs" href="#">
          <span className="material-symbols-outlined text-lg">monitor_heart</span>
          <span className="">System Health</span>
        </a>
        <a className="text-on-surface-variant flex items-center gap-3 px-4 py-2 hover:bg-white/5 font-label-mono text-xs" href="#">
          <span className="material-symbols-outlined text-lg">help_center</span>
          <span className="">Support</span>
        </a>
      </div>
    </aside>
  );
}

import SatelliteAutocomplete from "./SatelliteAutocomplete";
import { useGlobalState } from "@/context/GlobalStateContext";

export function TopNav() {
  const [time, setTime] = React.useState<Date | null>(null);
  const { satelliteName, setSatelliteName } = useGlobalState();

  React.useEffect(() => {
    setTime(new Date());
    const timer = setInterval(() => setTime(new Date()), 150);
    return () => clearInterval(timer);
  }, []);

  return (
    <header className="fixed top-0 z-50 flex justify-between items-center w-full px-8 h-16 bg-glass-surface backdrop-blur-md border-b border-glass-border shadow-[0_0_15px_rgba(34,211,238,0.1)] mt-4 mx-6 rounded-2xl left-6 right-6" style={{ width: "calc(100% - 48px)" }}>
      <div className="flex items-center gap-6">
        <Link href="/" className="font-headline-md text-signal-cyan font-bold tracking-tighter hover:opacity-80 transition-opacity">
          OrbiQT Sat-XAI
        </Link>
        <nav className="hidden md:flex gap-4 items-center">
          <div className="flex items-center text-signal-cyan border-b-2 border-signal-cyan font-bold font-label-mono pb-1 relative group hover:bg-signal-cyan/10 transition-colors px-2 rounded-t-sm">
            <span className="material-symbols-outlined text-[14px] mr-1.5 opacity-60 group-hover:opacity-100 transition-opacity">track_changes</span>
            <SatelliteAutocomplete 
              value={satelliteName}
              onChange={setSatelliteName}
              inputClassName="bg-transparent text-signal-cyan font-bold font-label-mono placeholder-signal-cyan/50 focus:outline-none uppercase p-0 m-0 leading-none h-auto border-0 focus:ring-0 cursor-pointer"
              inputStyle={{ width: `${Math.max(satelliteName.length, 5)}ch` }}
              className=""
            />
            <span className="ml-2 opacity-80">| NOMINAL</span>
          </div>
          <a className="text-on-surface-variant font-label-mono hover:text-signal-cyan transition-all ml-4" href="#">
            {time ? `UTC ${time.toISOString().replace('T', ' ').substring(11, 23)}` : "UTC ..."}
          </a>
        </nav>
      </div>
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2 mr-4">
          <span className="material-symbols-outlined text-signal-cyan text-sm">settings</span>
          <span className="material-symbols-outlined text-signal-cyan text-sm">notifications</span>
          <span className="material-symbols-outlined text-signal-cyan text-sm">account_circle</span>
        </div>
        <button className="bg-signal-cyan text-on-primary px-6 py-2 font-bold font-label-mono hover:shadow-[0_0_20px_rgba(34,211,238,0.4)] transition-all active:scale-95 duration-150">
          EXECUTE MISSION
        </button>
      </div>
    </header>
  );
}
