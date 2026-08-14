"use client";

import { Info, RefreshCw, WifiOff } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import ActivityFeed from "@/components/shared/ActivityFeed";
import MissionContextBar from "@/components/mission/MissionContextBar";
import OrbitGlobe from "@/components/tracker/OrbitGlobe";
import LiveReadouts from "@/components/tracker/LiveReadouts";
import NextPassTimeline from "@/components/tracker/NextPassTimeline";
import { useLiveOrbit } from "@/hooks/useLiveOrbit";
import { usePassAnalysis } from "@/hooks/usePassAnalysis";
import { missionConfigKey } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";
import { formatNumber } from "@/lib/analytics/formatters";
import { ApiError } from "@/lib/api/types";
import type { TrackerConnectionState, TrackerEvent } from "@/lib/tracker/types";
import { trackerEventId } from "@/lib/tracker/types";
import type { PayloadKey } from "@/lib/analytics/derivations";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) return error.message;
  return "The live tracker could not reach the backend.";
}

function StatusBanner({ connection, message }: { connection: TrackerConnectionState; message?: string }) {
  if (connection === "live") return null;
  const isOffline = connection === "offline";
  return (
    <div className={`tracker-status-banner tracker-status-banner-${connection}`} role={isOffline ? "alert" : "status"}>
      {isOffline ? <WifiOff size={17} /> : <RefreshCw size={17} className={connection === "connecting" || connection === "reconnecting" ? "spin" : undefined} />}
      <span>{message ?? (connection === "connecting" ? "Connecting to the live-orbit feed…" : connection === "reconnecting" ? "Live stream interrupted. Reconnecting automatically…" : connection === "stale" ? "The last fix is stale. Retrying in the background." : "Live orbit is offline.")}</span>
    </div>
  );
}

export default function TrackerPageClient() {
  const router = useRouter();
  const { config, hydrated } = useMissionConfig();
  const configKey = missionConfigKey(config);
  const orbit = useLiveOrbit(config, hydrated);
  const pass = usePassAnalysis(config);
  const [events, setEvents] = useState<TrackerEvent[]>([]);
  const [passRunning, setPassRunning] = useState(false);
  const [passError, setPassError] = useState("");
  const [cameraRevision, setCameraRevision] = useState(0);
  const previousConfigRef = useRef<string | null>(null);
  const previousHorizonRef = useRef<boolean | null>(null);
  const previousSatelliteRef = useRef<string | null>(null);
  const cameraConfigRef = useRef<string | null>(null);
  const previousOrbitErrorRef = useRef(false);

  const addEvent = (event: Omit<TrackerEvent, "id" | "at">) => {
    setEvents((current) => [{ ...event, id: trackerEventId(), at: new Date().toISOString() }, ...current].slice(0, 8));
  };

  useEffect(() => {
    if (!hydrated) return;
    if (previousConfigRef.current && previousConfigRef.current !== configKey) {
      addEvent({ severity: "info", title: "Mission configuration changed", detail: `${config.satellite_name} is now the selected satellite.` });
      previousHorizonRef.current = null;
      cameraConfigRef.current = null;
    }
    previousConfigRef.current = configKey;
  }, [config.satellite_name, configKey, hydrated]);

  useEffect(() => {
    const liveData = orbit.data;
    const position = liveData?.current_position;
    if (!liveData || !position) return;
    const above = position.elevation_deg > 0;
    if (previousHorizonRef.current !== null && previousHorizonRef.current !== above) {
      addEvent({
        severity: above ? "success" : "info",
        title: above ? "Satellite acquired" : "Satellite left the horizon",
        detail: above ? `Line of sight is available at ${formatNumber(position.elevation_deg, 2)}° elevation.` : "The configured station no longer has a direct line of sight.",
      });
    }
    previousHorizonRef.current = above;
    if (previousSatelliteRef.current !== liveData.satellite) {
      previousSatelliteRef.current = liveData.satellite;
      addEvent({ severity: "success", title: "Live fix received", detail: `${liveData.satellite} position and 90-minute trajectory loaded.` });
    }
    if (cameraConfigRef.current !== configKey) {
      cameraConfigRef.current = configKey;
      setCameraRevision((current) => current + 1);
    }
  }, [configKey, orbit.data]);

  useEffect(() => {
    if (!orbit.isError) {
      if (previousOrbitErrorRef.current && orbit.data) addEvent({ severity: "success", title: "Live feed restored", detail: "The tracker received a fresh position update." });
      previousOrbitErrorRef.current = false;
      return;
    }
    if (!previousOrbitErrorRef.current) addEvent({ severity: "error", title: "Live feed unavailable", detail: errorMessage(orbit.error) });
    previousOrbitErrorRef.current = true;
  }, [orbit.data, orbit.error, orbit.isError]);

  const connection = useMemo<TrackerConnectionState>(() => {
    if (orbit.streamStatus === "reconnecting") return "reconnecting";
    if (orbit.streamStatus === "stale") return "stale";
    if (orbit.streamStatus === "offline") return "offline";
    if (orbit.streamStatus === "connecting") return "connecting";
    return "live";
  }, [orbit.streamStatus]);

  const runPass = async () => {
    setPassRunning(true);
    setPassError("");
    addEvent({ severity: "info", title: "Pass calculation started", detail: "Running the next-pass solver and payload window optimiser." });
    try {
      await pass.run();
      addEvent({ severity: "success", title: "Next pass calculated", detail: "The pass result is ready here and in Pass Analytics." });
    } catch (error) {
      const message = errorMessage(error);
      setPassError(message);
      addEvent({ severity: "error", title: "Pass calculation failed", detail: message });
    } finally {
      setPassRunning(false);
    }
  };

  const openPayload = (payload: PayloadKey) => {
    router.push(`/analytics?payload=${encodeURIComponent(payload)}`);
  };

  const cameraKey = `${configKey}:${cameraRevision}`;
  const isInitialLoading = hydrated && orbit.isPending && !orbit.data;
  const hasLiveError = orbit.isError && !orbit.data;

  return (
    <div className="orbiqt-page tracker-page">
      <main id="tracker" className="tracker-main">
        <MissionContextBar />
        <section className="tracker-heading site-shell" data-scroll-reveal="up" aria-labelledby="tracker-page-title">
          <div className="tracker-heading-copy">
            <div className="eyebrow">LIVE TRACKER</div>
            <h1 id="tracker-page-title" className="display">Track the live link<span className="dot">.</span></h1>
            <p>See where <strong>{config.satellite_name}</strong> is now, whether the station can see it, and how the next contact is shaping up.</p>
          </div>
          <div className="tracker-heading-status">
            <span className={`tracker-heading-pill tracker-heading-pill-${connection}`}><i /> {connection === "live" ? "Receiving live positions" : connection === "connecting" ? "Connecting" : connection === "reconnecting" ? "Reconnecting" : connection === "stale" ? "Last fix is stale" : "Backend unavailable"}</span>
            <small>Polling every 5 seconds while this page is visible</small>
          </div>
        </section>

        <div className="site-shell tracker-content">
          <StatusBanner connection={connection} message={hasLiveError ? errorMessage(orbit.error) : undefined} />
          {isInitialLoading && <div className="tracker-loading-grid"><div className="tracker-loading-globe" /><div className="tracker-loading-rail" /></div>}
          {!isInitialLoading && (
            <section className="tracker-workspace" data-scroll-reveal="up">
              <OrbitGlobe data={orbit.data} config={config} cameraKey={cameraKey} connection={connection} onReset={() => setCameraRevision((current) => current + 1)} />
              <LiveReadouts data={orbit.data} config={config} updatedAt={orbit.dataUpdatedAt} />
            </section>
          )}

          <section className="tracker-pass-section" data-scroll-reveal="up">
            <NextPassTimeline result={pass.data} isRunning={passRunning || pass.isFetching} onRun={runPass} onOpenPayload={openPayload} />
            {passError && <div className="tracker-inline-error" role="alert"><Info size={16} /><span>{passError}</span><button type="button" onClick={runPass}>Retry</button></div>}
          </section>

          <ActivityFeed events={events} />
        </div>
        <footer className="analytics-footer tracker-footer site-shell"><span className="analytics-footer-logo">ORBIQT</span><span>Live orbital context for every mission decision.</span><Link href="/#cta">Book a Demo <span aria-hidden="true">→</span></Link></footer>
      </main>
    </div>
  );
}
