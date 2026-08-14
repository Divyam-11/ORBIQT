"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { clampPlaybackIndex, playbackIntervalMs } from "@/lib/simulator/derivations";
import type { PlaybackSpeed, PlaybackStatus } from "@/lib/simulator/types";
import type { PassMinute } from "@/lib/api/types";

export function usePassPlayback(passData: PassMinute[] | undefined) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [speed, setSpeedState] = useState<PlaybackSpeed>(1);
  const [status, setStatus] = useState<PlaybackStatus>("ready");
  const timerRef = useRef<number | null>(null);
  const statusRef = useRef<PlaybackStatus>("ready");
  const speedRef = useRef<PlaybackSpeed>(1);
  const dataLength = passData?.length ?? 0;

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const setPlaybackStatus = useCallback((next: PlaybackStatus) => {
    statusRef.current = next;
    setStatus(next);
  }, []);

  const pause = useCallback(() => {
    clearTimer();
    setPlaybackStatus(dataLength && currentIndex >= dataLength - 1 ? "complete" : "paused");
  }, [clearTimer, currentIndex, dataLength, setPlaybackStatus]);

  const schedule = useCallback(() => {
    clearTimer();
    if (statusRef.current !== "playing" || !dataLength) return;
    timerRef.current = window.setTimeout(() => {
      setCurrentIndex((previous) => {
        if (previous >= dataLength - 1) {
          clearTimer();
          setPlaybackStatus("complete");
          return dataLength - 1;
        }
        return previous + 1;
      });
    }, playbackIntervalMs(speedRef.current));
  }, [clearTimer, dataLength, setPlaybackStatus]);

  useEffect(() => {
    if (statusRef.current === "playing") schedule();
    return clearTimer;
  }, [clearTimer, currentIndex, schedule, speed]);

  useEffect(() => {
    clearTimer();
    const resetTimer = window.setTimeout(() => {
      setCurrentIndex(0);
      setPlaybackStatus("ready");
    }, 0);
    return () => window.clearTimeout(resetTimer);
  }, [clearTimer, passData, setPlaybackStatus]);

  useEffect(() => {
    const pauseWhenHidden = () => {
      if (document.visibilityState === "hidden" && statusRef.current === "playing") pause();
    };
    document.addEventListener("visibilitychange", pauseWhenHidden);
    return () => document.removeEventListener("visibilitychange", pauseWhenHidden);
  }, [pause]);

  const play = useCallback(() => {
    if (!dataLength) return;
    setCurrentIndex((previous) => {
      if (previous >= dataLength - 1) return 0;
      return previous;
    });
    setPlaybackStatus("playing");
  }, [dataLength, setPlaybackStatus]);

  const restart = useCallback(() => {
    clearTimer();
    setCurrentIndex(0);
    setPlaybackStatus("ready");
  }, [clearTimer, setPlaybackStatus]);

  const step = useCallback((delta: number) => {
    clearTimer();
    setCurrentIndex((previous) => clampPlaybackIndex(previous + delta, dataLength));
    setPlaybackStatus("paused");
  }, [clearTimer, dataLength, setPlaybackStatus]);

  const seek = useCallback((index: number) => {
    clearTimer();
    setCurrentIndex(clampPlaybackIndex(index, dataLength));
    setPlaybackStatus("paused");
  }, [clearTimer, dataLength, setPlaybackStatus]);

  const setSpeed = useCallback((nextSpeed: PlaybackSpeed) => {
    speedRef.current = nextSpeed;
    setSpeedState(nextSpeed);
  }, []);

  const currentMinute = passData?.[clampPlaybackIndex(currentIndex, dataLength)];

  return { currentIndex, currentMinute, speed, status, play, pause, restart, step, seek, setSpeed };
}
