"use client";

import { useEffect, useRef } from "react";
import { ArrowRight } from "lucide-react";

import styles from "./BetaGravityVideo.module.css";

const VIDEO_FPS = 24;
const clamp = (value: number) => Math.min(1, Math.max(0, value));
const ease = (value: number) => {
  const t = clamp(value);
  return t * t * (3 - 2 * t);
};
const LOOP_FADE_START = 0.92;
const COPY_REVEALS = [
  ["eyebrow", 0.8, 0.89],
  ["headline", 0.83, 0.94],
  ["accent", 0.87, 0.965],
  ["description", 0.91, 0.98],
  ["button", 0.945, 0.99],
] as const;
const SEQUENCE_PHASES = [
  ["one", 0.08, 0.32],
  ["two", 0.31, 0.57],
  ["three", 0.56, 0.84],
] as const;

export default function BetaGravityVideo() {
  const stageRef = useRef<HTMLElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const loopVideoRef = useRef<HTMLVideoElement | null>(null);
  const copyRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLAnchorElement | null>(null);

  useEffect(() => {
    const stage = stageRef.current;
    const viewport = viewportRef.current;
    const video = videoRef.current;
    const loopVideo = loopVideoRef.current;
    const copy = copyRef.current;
    const button = buttonRef.current;
    if (!stage || !viewport || !video || !loopVideo || !copy || !button) return;

    const staticLayout = window.matchMedia("(prefers-reduced-motion: reduce), (max-height: 560px)");
    let animationFrame = 0;

    const updateSequence = (progress: number) => {
      const metaOpacity = ease((progress - 0.04) / 0.12) * ease((0.86 - progress) / 0.12);
      viewport.style.setProperty("--sequence-meta", String(metaOpacity));
      for (const [name, start, end] of SEQUENCE_PHASES) {
        const phaseOpacity = ease((progress - start) / 0.07) * ease((end - progress) / 0.08);
        viewport.style.setProperty(`--sequence-${name}`, String(phaseOpacity));
      }
    };

    const updateCopy = (progress: number) => {
      for (const [name, start, end] of COPY_REVEALS) {
        viewport.style.setProperty(`--reveal-${name}`, String(ease((progress - start) / (end - start))));
      }
      viewport.style.setProperty("--copy-shade", String(ease((progress - 0.8) / 0.16)));
      copy.inert = progress <= 0.8;
      copy.setAttribute("aria-hidden", String(progress <= 0.8));
      button.tabIndex = progress >= 0.99 ? 0 : -1;
      button.dataset.ready = String(progress >= 0.99);
      button.dataset.visible = String(progress > 0.945);
    };

    const updateVideo = () => {
      animationFrame = 0;
      if (staticLayout.matches) return;

      const scrollDistance = Math.max(stage.offsetHeight - viewport.offsetHeight, 1);
      const bounds = stage.getBoundingClientRect();
      const progress = clamp(-bounds.top / scrollDistance);
      // The closing copy must still work while the video is loading or unavailable.
      updateSequence(progress);
      updateCopy(progress);
      if (video.readyState >= 1 && Number.isFinite(video.duration)) {
        const time = progress * Math.max(0, video.duration - 1 / VIDEO_FPS);
        if (!video.seeking && Math.abs(video.currentTime - time) > 1 / 60) video.currentTime = time;
      }

      const loopFade = ease((progress - LOOP_FADE_START) / (1 - LOOP_FADE_START));
      video.style.opacity = String(1 - loopFade);
      loopVideo.style.opacity = String(loopFade);
      const visible = bounds.bottom > 0 && bounds.top < window.innerHeight && !document.hidden;
      if (progress >= LOOP_FADE_START && visible) {
        void loopVideo.play().catch(() => undefined);
      } else {
        loopVideo.pause();
        if (progress < LOOP_FADE_START && loopVideo.currentTime > 0) loopVideo.currentTime = 0;
      }
    };

    const scheduleUpdate = () => {
      if (!animationFrame) animationFrame = window.requestAnimationFrame(updateVideo);
    };

    const configure = () => {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = 0;
      stage.dataset.enhanced = String(!staticLayout.matches);
      if (staticLayout.matches) {
        video.pause();
        loopVideo.pause();
        video.style.opacity = "0";
        loopVideo.style.opacity = "1";
        updateSequence(0);
        updateCopy(1);
        return;
      }
      scheduleUpdate();
    };

    configure();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", configure);
    document.addEventListener("visibilitychange", scheduleUpdate);
    video.addEventListener("loadedmetadata", scheduleUpdate);
    video.addEventListener("loadeddata", scheduleUpdate);
    video.addEventListener("seeked", scheduleUpdate);
    loopVideo.addEventListener("loadedmetadata", scheduleUpdate);
    loopVideo.addEventListener("loadeddata", scheduleUpdate);
    staticLayout.addEventListener("change", configure);

    return () => {
      window.cancelAnimationFrame(animationFrame);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", configure);
      document.removeEventListener("visibilitychange", scheduleUpdate);
      video.removeEventListener("loadedmetadata", scheduleUpdate);
      video.removeEventListener("loadeddata", scheduleUpdate);
      video.removeEventListener("seeked", scheduleUpdate);
      loopVideo.removeEventListener("loadedmetadata", scheduleUpdate);
      loopVideo.removeEventListener("loadeddata", scheduleUpdate);
      staticLayout.removeEventListener("change", configure);
      video.pause();
      loopVideo.pause();
    };
  }, []);

  return (
    <section ref={stageRef} data-beta-scene="gravity" className={styles.section} aria-label="Scroll through the gravity sequence">
      <div id="cta" className={styles.ctaAnchor} aria-hidden="true" />
      <div ref={viewportRef} data-beta-viewport className={styles.viewport}>
        <video
          ref={videoRef}
          className={styles.video}
          src="/orbiqt-beta-gravity.mp4"
          poster="/orbiqt-beta-gravity-poster.jpg"
          preload="auto"
          muted
          playsInline
          aria-hidden="true"
          tabIndex={-1}
        />
        <video
          ref={loopVideoRef}
          className={styles.loopVideo}
          src="/orbiqt-beta-orbit-loop.mp4"
          poster="/orbiqt-beta-orbit-loop-poster.jpg"
          preload="auto"
          muted
          loop
          playsInline
          aria-hidden="true"
          tabIndex={-1}
        />
        <div className={styles.scrim} aria-hidden="true" />
        <div className={styles.copyShade} aria-hidden="true" />
        <div className={styles.sequenceOverlay} aria-hidden="true">
          <div className={styles.sequenceMeta}>
            <span>GRAVITY SEQUENCE</span>
            <span>ORBIQT / 01—03</span>
            <i aria-hidden="true" />
          </div>
          <div className={`${styles.phase} ${styles.phaseOne}`}>
            <span className={styles.phaseIndex}>01 / ORBITAL DATA</span>
            <strong>Signal is never still.</strong>
            <p>Every contact leaves a trace through the noise.</p>
          </div>
          <div className={`${styles.phase} ${styles.phaseTwo}`}>
            <span className={styles.phaseIndex}>02 / PREDICTION ENGINE</span>
            <strong>Find the next window.</strong>
            <p>Turn changing conditions into a decision you can act on.</p>
          </div>
          <div className={`${styles.phase} ${styles.phaseThree}`}>
            <span className={styles.phaseIndex}>03 / MISSION CONTROL</span>
            <strong>Make every pass count.</strong>
            <p>One operational picture, carried all the way through.</p>
          </div>
        </div>
        <div ref={copyRef} className={styles.closingCopy}>
          <div className={styles.eyebrow}>
            <span className={styles.signalLine} aria-hidden="true" />
            <p>SEE ORBIQT IN ACTION</p>
          </div>
          <h2 className={styles.heading}>
            <span className={styles.lineMask}>
              <span className={styles.headlineLine}>Ready to launch</span>
            </span>{" "}
            <span className={styles.lineMask}>
              <span className={styles.accentLine}>
                <span className={styles.accent}>smarter</span> missions<span className={styles.accent}>.</span>
              </span>
            </span>
          </h2>
          <p className={styles.description}>
            Experience real-time tracking, predictive analytics,<br className={styles.desktopBreak} />
            {" "}and intelligent decision-making—unified in one platform.
          </p>
          <div className={styles.buttonReveal}>
            <a ref={buttonRef} className={styles.demoButton} href="#top">
              Book a Demo <ArrowRight size={21} strokeWidth={1.7} aria-hidden="true" />
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}
