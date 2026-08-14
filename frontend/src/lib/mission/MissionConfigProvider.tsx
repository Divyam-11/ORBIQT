"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import type { LinkBudgetConfig } from "@/lib/api/types";
import { DEFAULT_MISSION_CONFIG, validateMissionConfig } from "@/lib/mission/config";

const STORAGE_KEY = "orbiqt:mission-config:v1";

type MissionConfigContextValue = {
  config: LinkBudgetConfig;
  hydrated: boolean;
  setConfig: (config: LinkBudgetConfig) => void;
  updateSatellite: (satellite_name: string) => void;
};

const MissionConfigContext = createContext<MissionConfigContextValue | null>(null);

export function MissionConfigProvider({ children }: { children: ReactNode }) {
  const [config, setConfigState] = useState<LinkBudgetConfig>(DEFAULT_MISSION_CONFIG);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    let nextConfig = DEFAULT_MISSION_CONFIG;
    try {
      const stored = window.localStorage.getItem(STORAGE_KEY);
      if (stored) {
        const parsed: unknown = JSON.parse(stored);
        const result = validateMissionConfig(parsed as LinkBudgetConfig);
        if (result.success) nextConfig = result.data;
      }
    } catch {
      // Keep the safe backend defaults when persisted state is unavailable.
    }
    const hydrationTimer = window.setTimeout(() => {
      setConfigState(nextConfig);
      setHydrated(true);
    }, 0);
    return () => window.clearTimeout(hydrationTimer);
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
  }, [config, hydrated]);

  const setConfig = useCallback((nextConfig: LinkBudgetConfig) => {
    const result = validateMissionConfig(nextConfig);
    if (result.success) setConfigState(result.data);
  }, []);

  const updateSatellite = useCallback((satellite_name: string) => {
    setConfigState((current) => ({ ...current, satellite_name }));
  }, []);

  const value = useMemo(() => ({ config, hydrated, setConfig, updateSatellite }), [config, hydrated, setConfig, updateSatellite]);
  return <MissionConfigContext.Provider value={value}>{children}</MissionConfigContext.Provider>;
}

export function useMissionConfig() {
  const value = useContext(MissionConfigContext);
  if (!value) throw new Error("useMissionConfig must be used inside MissionConfigProvider");
  return value;
}
