"use client";

import React, { useState, useEffect, useRef } from "react";

export default function SatelliteAutocomplete({ 
  value, 
  onChange, 
  className = "",
  inputClassName = "",
  inputStyle = {}
}: { 
  value: string; 
  onChange: (val: string) => void;
  className?: string;
  inputClassName?: string;
  inputStyle?: React.CSSProperties;
}) {
  const [satellites, setSatellites] = useState<string[]>([]);
  const [query, setQuery] = useState(value);
  const [isOpen, setIsOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetch("http://localhost:8000/satellites")
      .then(r => r.json())
      .then(d => {
        if (d.satellites) setSatellites(d.satellites);
      })
      .catch(e => console.error("Failed to fetch satellites", e));
  }, []);

  useEffect(() => {
    setQuery(value);
  }, [value]);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const filtered = query ? satellites.filter(s => s.toLowerCase().includes(query.toLowerCase())) : satellites;

  const isSelectedRef = useRef(false);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      if (isOpen && filtered.length > 0) {
        setQuery(filtered[0]);
        onChange(filtered[0]);
        isSelectedRef.current = true;
      } else {
        onChange(query);
      }
      setIsOpen(false);
    }
  };

  return (
    <div className={`relative ${className}`} ref={wrapperRef}>
      <input
        type="text"
        value={query}
        onFocus={() => {
          setIsOpen(true);
          isSelectedRef.current = false;
        }}
        onChange={(e) => {
          setQuery(e.target.value);
          setIsOpen(true);
          isSelectedRef.current = false;
        }}
        onBlur={(e) => {
          // Delay to let onClick on items fire first
          setTimeout(() => {
            if (!isSelectedRef.current) {
              onChange(e.target.value);
            }
          }, 200);
        }}
        onKeyDown={handleKeyDown}
        placeholder="Search satellite..."
        className={inputClassName || `w-full bg-black/30 border border-glass-border text-white text-sm font-label-mono px-3 py-2 rounded focus:outline-none focus:border-signal-cyan`}
        style={inputStyle}
      />
      {isOpen && filtered.length > 0 && (
        <ul className="absolute z-50 min-w-[220px] whitespace-nowrap mt-1 max-h-60 overflow-y-auto custom-scrollbar bg-[#0f172a] border border-glass-border rounded shadow-xl backdrop-blur-xl">
          {filtered.slice(0, 100).map((sat, i) => (
            <li 
              key={i} 
              className="px-3 py-2 font-label-mono text-[11px] text-on-surface-variant hover:bg-signal-cyan/20 hover:text-signal-cyan cursor-pointer transition-colors border-b border-white/5 last:border-0"
              onMouseDown={() => {
                isSelectedRef.current = true;
                setQuery(sat);
                onChange(sat);
                setIsOpen(false);
              }}
            >
              {sat}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
