"use client";

import { ChevronsLeft, ChevronsRight, Pause, Play, RotateCcw } from "lucide-react";

import type { PlaybackSpeed, PlaybackStatus } from "@/lib/simulator/types";

type PlaybackTransportProps = {
  currentIndex: number;
  length: number;
  speed: PlaybackSpeed;
  status: PlaybackStatus;
  onPlay: () => void;
  onPause: () => void;
  onRestart: () => void;
  onStep: (delta: number) => void;
  onSeek: (index: number) => void;
  onSpeedChange: (speed: PlaybackSpeed) => void;
};

export default function PlaybackTransport({ currentIndex, length, speed, status, onPlay, onPause, onRestart, onStep, onSeek, onSpeedChange }: PlaybackTransportProps) {
  const isPlaying = status === "playing";
  const max = Math.max(0, length - 1);
  return (
    <section className="simulator-transport surface" aria-labelledby="playback-controls-title">
      <div className="simulator-transport-head">
        <div>
          <div className="eyebrow">PLAYBACK CONTROL</div>
          <h2 id="playback-controls-title">Replay the pass minute by minute<span className="dot">.</span></h2>
        </div>
        <span className={`simulator-playback-status is-${status}`}><i /> {status === "playing" ? `${speed}× playback` : status === "complete" ? "Pass complete" : status === "paused" ? "Paused" : "Ready"}</span>
      </div>
      <div className="simulator-transport-controls" role="group" aria-label="Pass playback controls">
        <button className="simulator-icon-button" type="button" onClick={onRestart} disabled={!length} aria-label="Restart pass" title="Restart pass"><RotateCcw size={17} /></button>
        <button className="simulator-icon-button" type="button" onClick={() => onStep(-1)} disabled={!length || currentIndex <= 0} aria-label="Previous minute" title="Previous minute"><ChevronsLeft size={18} /></button>
        <button className="simulator-play-button" type="button" onClick={isPlaying ? onPause : onPlay} disabled={!length} aria-label={isPlaying ? "Pause playback" : "Play playback"} aria-pressed={isPlaying}>
          {isPlaying ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" />}
          <span>{isPlaying ? "Pause" : status === "complete" ? "Replay" : "Play"}</span>
        </button>
        <button className="simulator-icon-button" type="button" onClick={() => onStep(1)} disabled={!length || currentIndex >= max} aria-label="Next minute" title="Next minute"><ChevronsRight size={18} /></button>
        <label className="simulator-speed-control">Speed
          <select value={speed} onChange={(event) => onSpeedChange(Number(event.target.value) as PlaybackSpeed)} aria-label="Playback speed">
            <option value="0.5">0.5×</option>
            <option value="1">1×</option>
            <option value="2">2×</option>
            <option value="4">4×</option>
          </select>
        </label>
        <span className="simulator-position" aria-live="polite">{length ? `Minute ${currentIndex + 1} of ${length}` : "No pass loaded"}</span>
      </div>
      <label className="simulator-scrubber-label" htmlFor="pass-scrubber"><span>Pass position</span><span>{length ? `${currentIndex} min offset` : "Awaiting pass data"}</span></label>
      <input id="pass-scrubber" className="simulator-scrubber" type="range" min={0} max={max} value={length ? currentIndex : 0} disabled={!length} onChange={(event) => onSeek(Number(event.target.value))} aria-valuetext={length ? `Minute ${currentIndex + 1} of ${length}` : "No pass loaded"} />
    </section>
  );
}
