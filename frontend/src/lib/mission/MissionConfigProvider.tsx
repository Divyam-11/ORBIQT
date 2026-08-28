"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { fetchMissionConfig } from "@/lib/api/client";
import type { LinkBudgetConfig } from "@/lib/api/types";
import { missionConfigFromCatalog, validateMissionConfig } from "@/lib/mission/config";
import type { MissionConfigResponse } from "@/lib/api/types";

const STORAGE_KEY = "orbiqt:mission-config:v1";

type MissionConfigContextValue = {
  config: LinkBudgetConfig;
  hydrated: boolean;
  setConfig: (config: LinkBudgetConfig) => void;
  updateSatellite: (satellite_name: string) => void;
  configForSatellite: (satellite_name: string) => LinkBudgetConfig;
};

const MissionConfigContext = createContext<MissionConfigContextValue | null>(null);

export function MissionConfigProvider({ children }: { children: ReactNode }) {
  const [config, setConfigState] = useState<LinkBudgetConfig | null>(null);
  const [catalog, setCatalog] = useState<MissionConfigResponse | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchMissionConfig(controller.signal).then((nextCatalog) => {
      if (controller.signal.aborted) return;
      let nextConfig = missionConfigFromCatalog(nextCatalog);
      try {
        const stored = window.localStorage.getItem(STORAGE_KEY);
        if (stored) {
          const parsed: unknown = JSON.parse(stored);
          const result = validateMissionConfig(parsed as LinkBudgetConfig);
          if (result.success && nextCatalog.satellites.some((satellite) => satellite.name === result.data.satellite_name)) {
            // Rehydrate only the selected identity; RF and station values are
            // refreshed from the backend catalog after every roster change.
            nextConfig = missionConfigFromCatalog(nextCatalog, result.data.satellite_name);
          }
        }
      } catch {
        // A stale or blocked browser cache must not prevent catalog startup.
      }
      setCatalog(nextCatalog);
      setConfigState(nextConfig);
      setHydrated(true);
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      setLoadError(error instanceof Error ? error.message : "The backend mission catalog is unavailable.");
      setHydrated(true);
    });
    return () => controller.abort();
  }, [retry]);

  useEffect(() => {
    if (!hydrated) return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
  }, [config, hydrated]);

  const setConfig = useCallback((nextConfig: LinkBudgetConfig) => {
    const result = validateMissionConfig(nextConfig);
    if (!result.success) return;
    // Preserve operator edits. Catalog values are defaults for a selected
    // satellite, not a reason to discard a submitted link-budget override.
    setConfigState(result.data);
  }, []);

  const updateSatellite = useCallback((satellite_name: string) => {
    if (!catalog) return;
    setConfigState(missionConfigFromCatalog(catalog, satellite_name));
  }, [catalog]);

  const configForSatellite = useCallback((satellite_name: string) => {
    if (catalog) return missionConfigFromCatalog(catalog, satellite_name);
    if (config) return config;
    throw new Error("The mission catalog is still loading.");
  }, [catalog, config]);

  const value = useMemo(() => (config ? { config, hydrated, setConfig, updateSatellite, configForSatellite } : null), [config, hydrated, setConfig, updateSatellite, configForSatellite]);
  if (!config || !value) {
    return (
      <div className="mission-config-loading" role="status">
        <p>{loadError ?? "Loading mission configuration…"}</p>
        {loadError && <button type="button" onClick={() => setRetry((current) => current + 1)}>Retry</button>}
      </div>
    );
  }
  return <MissionConfigContext.Provider value={value}>{children}</MissionConfigContext.Provider>;
}

export function useMissionConfig() {
  const value = useContext(MissionConfigContext);
  if (!value) throw new Error("useMissionConfig must be used inside MissionConfigProvider");
  return value;
}
