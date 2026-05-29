"use client";
import React, { createContext, useContext, useState } from "react";

type GlobalStateContextType = {
  satelliteName: string;
  setSatelliteName: (name: string) => void;
};

const GlobalStateContext = createContext<GlobalStateContextType | undefined>(undefined);

export function GlobalStateProvider({ children }: { children: React.ReactNode }) {
  const [satelliteName, setSatelliteName] = useState("SENTINEL-1A");
  
  return (
    <GlobalStateContext.Provider value={{ satelliteName, setSatelliteName }}>
      {children}
    </GlobalStateContext.Provider>
  );
}

export function useGlobalState() {
  const context = useContext(GlobalStateContext);
  if (!context) {
    throw new Error("useGlobalState must be used within GlobalStateProvider");
  }
  return context;
}
