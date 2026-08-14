"use client";

import { Settings2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import BackendStatus from "@/components/mission/BackendStatus";
import MissionConfigDialog from "@/components/mission/MissionConfigDialog";
import SatelliteSelector from "@/components/mission/SatelliteSelector";
import { formatConfigValue } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";

export default function MissionContextBar() {
  const { config, updateSatellite } = useMissionConfig();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [now, setNow] = useState<Date | null>(null);
  const configButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const initialTimer = window.setTimeout(() => setNow(new Date()), 0);
    const interval = window.setInterval(() => setNow(new Date()), 1000);
    return () => {
      window.clearTimeout(initialTimer);
      window.clearInterval(interval);
    };
  }, []);

  const closeDialog = () => {
    setDialogOpen(false);
    window.setTimeout(() => configButtonRef.current?.focus(), 0);
  };

  return (
    <>
      <div className="mission-context-bar site-shell">
        <SatelliteSelector value={config.satellite_name} onChange={updateSatellite} compact />
        <div className="mission-context-details">
          <span><b>GS</b> {formatConfigValue(config.lat, 3)}°, {formatConfigValue(config.lon, 3)}°</span>
          <span><b>RF</b> {formatConfigValue(config.freq_ghz, 2)} GHz</span>
          <span><b>UTC</b> {now ? now.toISOString().slice(11, 19) : "--:--:--"}</span>
        </div>
        <BackendStatus />
        <button ref={configButtonRef} className="config-open-button" type="button" onClick={() => setDialogOpen(true)}><Settings2 size={15} /> Configure</button>
      </div>
      {dialogOpen && <MissionConfigDialog open onClose={closeDialog} />}
    </>
  );
}
