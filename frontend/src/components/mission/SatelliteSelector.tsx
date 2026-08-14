"use client";

import { Check, ChevronDown, LoaderCircle, Search } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { fetchSatellites } from "@/lib/api/client";

type SatelliteSelectorProps = {
  value: string;
  onChange: (value: string) => void;
  compact?: boolean;
  disabled?: boolean;
};

export default function SatelliteSelector({ value, onChange, compact = false, disabled = false }: SatelliteSelectorProps) {
  const listId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const [draftQuery, setDraftQuery] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const satellitesQuery = useQuery({
    queryKey: ["satellites"],
    queryFn: ({ signal }) => fetchSatellites(signal),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 1000 * 60 * 60,
  });

  useEffect(() => {
    const close = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);

  const satellites = satellitesQuery.data?.satellites;
  const query = draftQuery ?? value;
  const filteredSatellites = useMemo(() => {
    const availableSatellites = satellites ?? [];
    const normalized = query.trim().toLowerCase();
    return availableSatellites.filter((satellite) => satellite.toLowerCase().includes(normalized));
  }, [query, satellites]);
  const matches = filteredSatellites.slice(0, 100);

  const commit = (nextValue: string) => {
    const exact = (satellites ?? []).find((satellite) => satellite.toLowerCase() === nextValue.trim().toLowerCase());
    if (exact) {
      onChange(exact);
    }
    setDraftQuery(null);
    setOpen(false);
  };

  return (
    <div className={`satellite-selector ${compact ? "satellite-selector-compact" : ""}`} ref={rootRef}>
      <label htmlFor={`${listId}-input`}>Active satellite</label>
      <div className="satellite-input-wrap">
        <Search size={16} strokeWidth={1.7} aria-hidden="true" />
        <input
          id={`${listId}-input`}
          role="combobox"
          aria-controls={listId}
          aria-expanded={open}
          aria-autocomplete="list"
          value={query}
          disabled={disabled}
          placeholder={satellitesQuery.isLoading ? "Loading satellites" : "Search satellites"}
          onChange={(event) => {
            setDraftQuery(event.target.value);
            setOpen(true);
          }}
          onFocus={() => {
            // Start with an empty search so the dropdown shows the available
            // satellites instead of filtering by the current selection.
            setDraftQuery("");
            setOpen(true);
          }}
          onBlur={() => window.setTimeout(() => commit(query), 120)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setDraftQuery(null);
              setOpen(false);
            }
            if (event.key === "Enter") {
              event.preventDefault();
              if (matches[0]) commit(matches[0]);
            }
          }}
        />
        {satellitesQuery.isLoading ? <LoaderCircle className="spin" size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
      </div>
      {open && !disabled && (
        <div className="satellite-results" id={listId} role="listbox" aria-label="Satellite matches">
          {satellitesQuery.isError && <div className="satellite-result-empty">Satellite list unavailable. You can retry from the page.</div>}
          {!satellitesQuery.isError && matches.length === 0 && <div className="satellite-result-empty">No matching satellite found.</div>}
          {matches.map((satellite) => (
            <button
              type="button"
              role="option"
              aria-selected={satellite === value}
              className="satellite-result"
              key={satellite}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => commit(satellite)}
            >
              <span>{satellite}</span>
              {satellite === value && <Check size={15} aria-hidden="true" />}
            </button>
          ))}
          {filteredSatellites.length > matches.length && (
            <div className="satellite-result-empty">
              Showing {matches.length} of {filteredSatellites.length.toLocaleString()} matches. Keep typing to narrow.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
