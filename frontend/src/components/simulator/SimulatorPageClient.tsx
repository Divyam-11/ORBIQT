"use client";

import { Info, Play, RefreshCw, TimerReset } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import AsyncState from "@/components/shared/AsyncState";
import MissionConfigBar from "@/components/mission/MissionContextBar";
import MissionConfigForm from "@/components/mission/MissionConfigForm";
import SpecularButton from "@/components/SpecularButton";
import SpotlightCard from "@/components/SpotlightCard";
import CurrentMinuteCard from "@/components/simulator/CurrentMinuteCard";
import EnvironmentPanel from "@/components/simulator/EnvironmentPanel";
import PassPlaybackChart from "@/components/simulator/PassPlaybackChart";
import PassPlaybackGlobe from "@/components/simulator/PassPlaybackGlobe";
import PlaybackLog from "@/components/simulator/PlaybackLog";
import PlaybackTransport from "@/components/simulator/PlaybackTransport";
import { usePassAnalysis } from "@/hooks/usePassAnalysis";
import { isWindowAvailable, ApiError, type LinkBudgetConfig, type SimulatePassResponse } from "@/lib/api/types";
import { defaultPayloadKey, parseResponseSatellite, type PayloadKey } from "@/lib/analytics/derivations";
import { formatDuration, formatLocal, formatNumber, formatUtc } from "@/lib/analytics/formatters";
import { missionConfigKey } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";
import { buildPlaybackEntries } from "@/lib/simulator/derivations";
import { usePassPlayback } from "@/hooks/usePassPlayback";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.message === "Could not find an upcoming pass.") return "No pass above 10° was found in the next two days. Try another satellite or ground station.";
    if (error.message === "Model not loaded. Train the AI model first.") return "The ranking model is not available on this backend yet.";
    return error.message;
  }
  return "The simulator could not read a valid pass result. Please try again.";
}

function ResultIdentity({ result, config, updatedAt, mounted }: { result: SimulatePassResponse; config: LinkBudgetConfig; updatedAt: number; mounted: boolean }) {
  const first = result.pass_data[0]?.timestamp;
  const last = result.pass_data[result.pass_data.length - 1]?.timestamp;
  return (
    <section className="simulator-result-identity" aria-label="Pass simulation metadata">
      <div><span>Satellite</span><strong>{parseResponseSatellite(result.pass_id, config.satellite_name)}</strong><small>{result.pass_id}</small></div>
      <div><span>Pass span</span><strong>{formatDuration(result.pass_data.length)}</strong><small>{formatUtc(first)} → {formatUtc(last)} UTC</small></div>
      <div><span>Best minute</span><strong>Offset +{result.best_time_instance.minute_offset}</strong><small>{formatUtc(result.best_time_instance.timestamp)} UTC · {formatNumber(result.best_time_instance.rank_score, 3)} ordinal</small></div>
      <div><span>Engine latency</span><strong>{formatNumber(result.latency_ms, 0)} ms</strong><small>{updatedAt ? `Result ${formatLocal(new Date(updatedAt), mounted)}` : "Result age unavailable"}</small></div>
    </section>
  );
}

function SimulatorConfigPanel({ config, hydrated, isRunning, onApply }: { config: LinkBudgetConfig; hydrated: boolean; isRunning: boolean; onApply: (nextConfig: LinkBudgetConfig) => void }) {
  return (
    <SpotlightCard className="simulator-config-panel" spotlightColor="rgba(242, 121, 27, 0.15)">
      <div className="simulator-config-heading"><div><div className="eyebrow">MISSION INPUT</div><h2>Set the link budget for this replay<span className="dot">.</span></h2></div><span className="simulator-config-state"><i /> {hydrated ? "Saved across pages" : "Restoring configuration"}</span></div>
      <p className="simulator-config-intro">Apply a complete configuration to calculate the next usable pass. Editing fields alone never starts a backend request.</p>
      <MissionConfigForm initialConfig={config} onSubmit={onApply} submitLabel={isRunning ? "Calculating pass…" : "Apply and simulate"} />
    </SpotlightCard>
  );
}

export default function SimulatorPageClient() {
  const { config, hydrated, setConfig } = useMissionConfig();
  const currentConfigKey = missionConfigKey(config);
  const pass = usePassAnalysis(config);
  const [lastResult, setLastResult] = useState<SimulatePassResponse | null>(null);
  const [lastResultKey, setLastResultKey] = useState<string | null>(null);
  const [runError, setRunError] = useState("");
  const [mounted, setMounted] = useState(false);
  const [pendingRunKey, setPendingRunKey] = useState<string | null>(null);
  const [selectedPayload, setSelectedPayload] = useState<PayloadKey | null>(null);
  const [cameraRevision, setCameraRevision] = useState(0);
  const [requestedPayload, setRequestedPayload] = useState<PayloadKey | null>(null);

  const isStale = Boolean(lastResult && lastResultKey && lastResultKey !== currentConfigKey);
  const result = !isStale ? pass.data ?? lastResult : null;
  const playback = usePassPlayback(result?.pass_data);
  const activeWindow = selectedPayload && result ? result.payload_windows[selectedPayload] : undefined;
  const availableWindow = activeWindow && isWindowAvailable(activeWindow) ? activeWindow : undefined;
  const playbackEntries = result ? buildPlaybackEntries(result, playback.currentIndex, selectedPayload) : [];

  useEffect(() => {
    const timer = window.setTimeout(() => setMounted(true), 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const searchPayload = new URLSearchParams(window.location.search).get("payload");
    if (searchPayload === "telemetry_1min" || searchPayload === "imagery_3min" || searchPayload === "sar_5min") {
      const timer = window.setTimeout(() => setRequestedPayload(searchPayload), 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, []);

  useEffect(() => {
    if (!pass.data) return;
    const timer = window.setTimeout(() => {
      setLastResult(pass.data!);
      setLastResultKey(currentConfigKey);
      setCameraRevision((current) => current + 1);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [currentConfigKey, pass.data]);

  useEffect(() => {
    if (!result) {
      const timer = window.setTimeout(() => setSelectedPayload(null), 0);
      return () => window.clearTimeout(timer);
    }
    const requested = requestedPayload && isWindowAvailable(result.payload_windows[requestedPayload]) ? requestedPayload : null;
    const currentAvailable = selectedPayload && isWindowAvailable(result.payload_windows[selectedPayload]);
    if (requested || !currentAvailable) {
      const timer = window.setTimeout(() => setSelectedPayload(requested ?? defaultPayloadKey(result)), 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [requestedPayload, result, selectedPayload]);

  const runSimulation = useCallback(async () => {
    setRunError("");
    try {
      const nextResult = await pass.run();
      setLastResult(nextResult);
      setLastResultKey(currentConfigKey);
      setSelectedPayload((current) => current && isWindowAvailable(nextResult.payload_windows[current]) ? current : defaultPayloadKey(nextResult));
      setCameraRevision((current) => current + 1);
    } catch (error) {
      setRunError(errorMessage(error));
    }
  }, [currentConfigKey, pass]);

  useEffect(() => {
    if (!pendingRunKey || pendingRunKey !== currentConfigKey || !hydrated) return;
    const timer = window.setTimeout(() => {
      setPendingRunKey(null);
      void runSimulation();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [currentConfigKey, hydrated, pendingRunKey, runSimulation]);

  const applyConfig = (nextConfig: LinkBudgetConfig) => {
    const nextKey = missionConfigKey(nextConfig);
    setRunError("");
    setConfig(nextConfig);
    if (nextKey === currentConfigKey) void runSimulation();
    else setPendingRunKey(nextKey);
  };

  const isRunning = pass.isFetching || Boolean(pendingRunKey);
  const cameraKey = `${result?.pass_id ?? "empty"}:${cameraRevision}`;

  return (
    <div className="orbiqt-page simulator-page">
      <main id="simulator" className="simulator-main">
        <MissionConfigBar />
        <section className="simulator-heading site-shell" data-scroll-reveal="up" aria-labelledby="simulator-page-title">
          <div><div className="eyebrow">PASS SIMULATOR</div><h1 id="simulator-page-title" className="display">Replay the pass<span className="dot">.</span></h1><p>Step through one real predicted pass to see how geometry, weather, signal quality, and model ranking change minute by minute.</p></div>
          <div className="simulator-heading-status"><span className={`simulator-heading-pill ${result ? `is-${playback.status}` : isRunning ? "is-loading" : "is-idle"}`}><i /> {result ? playback.status === "playing" ? `${playback.speed}× playback active` : playback.status === "complete" ? "Pass complete" : playback.status === "paused" ? `Paused at +${playback.currentMinute?.minute_offset ?? 0} min` : "Ready to replay" : isRunning ? "Calculating pass" : isStale ? "Configuration changed" : "Ready to calculate"}</span><small>{result ? `Result age · ${pass.dataUpdatedAt ? formatLocal(new Date(pass.dataUpdatedAt), mounted) : "unknown"}` : "No pass request has been made for this configuration."}</small></div>
        </section>

        <div className="site-shell simulator-content">
          <section className="simulator-config-section" data-scroll-reveal="up"><SimulatorConfigPanel config={config} hydrated={hydrated} isRunning={isRunning} onApply={applyConfig} /></section>
          {runError && <div className="simulator-inline-error" role="alert"><Info size={17} /><span>{runError}</span><button type="button" onClick={() => void runSimulation()}><RefreshCw size={15} /> Retry</button></div>}
          {isRunning && <AsyncState tone="loading" icon={<RefreshCw className="spin" size={20} />} title="Calculating the next usable pass" body="Fetching the physical context, ranking every minute, and preparing the replay." />}
          {!isRunning && !result && !runError && !isStale && <AsyncState icon={<TimerReset size={21} />} title="No pass loaded yet" body="Apply a mission configuration to calculate a pass. A matching result from Analytics or Tracker will appear here immediately." action={<button className="secondary-action" type="button" onClick={() => void runSimulation()}><Play size={15} /> Run the first simulation</button>} />}
          {!isRunning && !result && runError && <AsyncState tone="error" icon={<Info size={21} />} title="Simulation unavailable" body={runError} action={<button className="secondary-action" type="button" onClick={() => void runSimulation()}><RefreshCw size={15} /> Try again</button>} />}
          {!isRunning && isStale && <AsyncState tone="neutral" icon={<Info size={21} />} title="Configuration changed" body="The visible pass belongs to an earlier mission configuration. Apply and simulate the current values to continue." action={<button className="secondary-action" type="button" onClick={() => void runSimulation()}><Play size={15} /> Simulate current configuration</button>} />}
          {!isRunning && result && (
            <div className="simulator-results" key={`${result.pass_id}-${lastResultKey}`}>
              <ResultIdentity result={result} config={config} updatedAt={pass.dataUpdatedAt} mounted={mounted} />
              <PlaybackTransport currentIndex={playback.currentIndex} length={result.pass_data.length} speed={playback.speed} status={playback.status} onPlay={playback.play} onPause={playback.pause} onRestart={playback.restart} onStep={playback.step} onSeek={playback.seek} onSpeedChange={playback.setSpeed} />
              <div className="simulator-main-grid" data-scroll-reveal="up">
                <PassPlaybackChart result={result} selectedPayload={selectedPayload} currentIndex={playback.currentIndex} onSelectPayload={setSelectedPayload} onSeek={playback.seek} />
                <CurrentMinuteCard minute={playback.currentMinute} selectedPayload={selectedPayload} selectedWindow={activeWindow} mounted={mounted} />
              </div>
              <div className="simulator-secondary-grid" data-scroll-reveal="up">
                <PassPlaybackGlobe passData={result.pass_data} config={config} currentIndex={playback.currentIndex} selectedWindow={availableWindow} cameraKey={cameraKey} onReset={() => setCameraRevision((current) => current + 1)} />
                <EnvironmentPanel minute={playback.currentMinute} config={config} />
              </div>
              <PlaybackLog entries={playbackEntries} />
              <section className="simulator-next-actions" aria-label="Next actions"><div><div className="eyebrow">DECISION CONTEXT</div><h2>Need the explanation behind this replay<span className="dot">?</span></h2><p>Open Analytics to inspect the SHAP receipt, signed feature effects, and the selected payload schedule.</p></div><SpecularButton href={`/analytics${selectedPayload ? `?payload=${encodeURIComponent(selectedPayload)}` : ""}`} size="sm" className="hero-specular">Explain this decision</SpecularButton></section>
            </div>
          )}
        </div>
        <footer className="analytics-footer simulator-footer site-shell"><span className="analytics-footer-logo">ORBIQT</span><span>Replay the model. Understand the link.</span><Link href="/#cta">Book a Demo <span aria-hidden="true">→</span></Link></footer>
      </main>
    </div>
  );
}
