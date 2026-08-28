"use client";

import { useEffect, useRef, useState } from "react";

import HeroTyping from "@/components/HeroTyping";
import SpecularButton from "@/components/SpecularButton";
import BetaGravityVideo from "./BetaGravityVideo";
import BetaFollowupVideo from "./BetaFollowupVideo";
import BetaFooter from "./BetaFooter";
import BetaSolutions from "./BetaSolutions";
import BetaTransitionLight from "./BetaTransitionLight";
import useBetaSceneTransitions from "./useBetaSceneTransitions";
import styles from "./BetaHero.module.css";

const VIDEO_FPS = 24;
const TYPING_END_FRAME = 5;
const COPY_EXIT_START_FRAME = 10;
const COPY_EXIT_END_FRAME = 15;
const SECONDARY_COPY_IN_START_FRAME = 30;
const SECONDARY_COPY_IN_END_FRAME = 35;
const SECONDARY_COPY_OUT_START_FRAME = 45;
const SECONDARY_COPY_OUT_END_FRAME = 50;
const SECONDARY_COPY_SWISH_DISTANCE = 280;
const TERTIARY_COPY_IN_START_FRAME = 53;
const TERTIARY_COPY_IN_END_FRAME = 58;
const TERTIARY_COPY_OUT_START_FRAME = 68;
const TERTIARY_COPY_OUT_END_FRAME = 73;
const QUATERNARY_COPY_IN_START_FRAME = 78;
const QUATERNARY_COPY_IN_END_FRAME = 83;
const QUATERNARY_COPY_OUT_START_FRAME = 93;
const QUATERNARY_COPY_OUT_END_FRAME = 98;

function Arrow() {
  return <span aria-hidden="true">→</span>;
}

export default function BetaHero() {
  const mainRef = useRef<HTMLElement | null>(null);
  const stageRef = useRef<HTMLElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const currentFrameRef = useRef(0);
  const typingCompletedRef = useRef(false);
  const [currentFrame, setCurrentFrame] = useState(0);
  const [typingCompleted, setTypingCompleted] = useState(false);

  useBetaSceneTransitions(mainRef);

  useEffect(() => {
    const stage = stageRef.current;
    const viewport = viewportRef.current;
    const video = videoRef.current;
    if (!stage || !viewport || !video) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let animationFrame = 0;

    const updateVideo = () => {
      animationFrame = 0;
      if (reducedMotion.matches || video.readyState < 1 || !Number.isFinite(video.duration)) return;

      const scrollDistance = Math.max(stage.offsetHeight - viewport.offsetHeight, 1);
      const top = stage.getBoundingClientRect().top;
      const progress = Math.min(1, Math.max(0, -top / scrollDistance));
      // Stop on the last frame of this 24 fps clip instead of seeking beyond it.
      const time = progress * Math.max(0, video.duration - 1 / 24);
      if (!video.seeking && Math.abs(video.currentTime - time) > 1 / 60) video.currentTime = time;

      const nextFrame = Math.round(video.currentTime * VIDEO_FPS);
      if (nextFrame >= TYPING_END_FRAME && !typingCompletedRef.current) {
        typingCompletedRef.current = true;
        setTypingCompleted(true);
      }
      if (nextFrame !== currentFrameRef.current) {
        currentFrameRef.current = nextFrame;
        setCurrentFrame(nextFrame);
      }
    };

    const scheduleUpdate = () => {
      if (!animationFrame) animationFrame = window.requestAnimationFrame(updateVideo);
    };

    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate);
    video.addEventListener("loadedmetadata", scheduleUpdate);
    video.addEventListener("loadeddata", scheduleUpdate);
    // Finish decoding each seek before moving to the latest scroll position.
    video.addEventListener("seeked", scheduleUpdate);
    reducedMotion.addEventListener("change", scheduleUpdate);
    scheduleUpdate();

    return () => {
      window.cancelAnimationFrame(animationFrame);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
      video.removeEventListener("loadedmetadata", scheduleUpdate);
      video.removeEventListener("loadeddata", scheduleUpdate);
      video.removeEventListener("seeked", scheduleUpdate);
      reducedMotion.removeEventListener("change", scheduleUpdate);
    };
    }, []);

  const copyExitProgress = Math.min(
    1,
    Math.max(0, (currentFrame - COPY_EXIT_START_FRAME) / (COPY_EXIT_END_FRAME - COPY_EXIT_START_FRAME)),
  );
  const copyMotionStyle = {
    transform: `translate3d(0, ${copyExitProgress * -100}%, 0)`,
    opacity: 1 - copyExitProgress,
    pointerEvents: copyExitProgress >= 1 ? "none" : "auto",
  } as const;
  const secondaryInProgress = Math.min(
    1,
    Math.max(0, (currentFrame - SECONDARY_COPY_IN_START_FRAME) / (SECONDARY_COPY_IN_END_FRAME - SECONDARY_COPY_IN_START_FRAME)),
  );
  const secondaryOutProgress = Math.min(
    1,
    Math.max(0, (currentFrame - SECONDARY_COPY_OUT_START_FRAME) / (SECONDARY_COPY_OUT_END_FRAME - SECONDARY_COPY_OUT_START_FRAME)),
  );
  const secondaryCopyStyle = {
    transform: `translate3d(${currentFrame < SECONDARY_COPY_IN_END_FRAME ? (1 - secondaryInProgress) * -SECONDARY_COPY_SWISH_DISTANCE : secondaryOutProgress * SECONDARY_COPY_SWISH_DISTANCE}px, 0, 0) rotate(${currentFrame < SECONDARY_COPY_IN_END_FRAME ? (1 - secondaryInProgress) * -5 : secondaryOutProgress * 5}deg) skewX(${currentFrame < SECONDARY_COPY_IN_END_FRAME ? (1 - secondaryInProgress) * -6 : secondaryOutProgress * 6}deg)`,
    opacity: currentFrame < SECONDARY_COPY_IN_START_FRAME
      ? 0
      : currentFrame < SECONDARY_COPY_IN_END_FRAME
        ? secondaryInProgress
        : 1 - secondaryOutProgress,
    pointerEvents: currentFrame < SECONDARY_COPY_IN_START_FRAME || currentFrame >= SECONDARY_COPY_OUT_END_FRAME ? "none" : "auto",
  } as const;
  const tertiaryInProgress = Math.min(
    1,
    Math.max(0, (currentFrame - TERTIARY_COPY_IN_START_FRAME) / (TERTIARY_COPY_IN_END_FRAME - TERTIARY_COPY_IN_START_FRAME)),
  );
  const tertiaryOutProgress = Math.min(
    1,
    Math.max(0, (currentFrame - TERTIARY_COPY_OUT_START_FRAME) / (TERTIARY_COPY_OUT_END_FRAME - TERTIARY_COPY_OUT_START_FRAME)),
  );
  const tertiaryCopyStyle = {
    transform: `translate3d(${currentFrame < TERTIARY_COPY_IN_END_FRAME ? (1 - tertiaryInProgress) * -SECONDARY_COPY_SWISH_DISTANCE : tertiaryOutProgress * SECONDARY_COPY_SWISH_DISTANCE}px, 0, 0) rotate(${currentFrame < TERTIARY_COPY_IN_END_FRAME ? (1 - tertiaryInProgress) * -5 : tertiaryOutProgress * 5}deg) skewX(${currentFrame < TERTIARY_COPY_IN_END_FRAME ? (1 - tertiaryInProgress) * -6 : tertiaryOutProgress * 6}deg)`,
    opacity: currentFrame < TERTIARY_COPY_IN_START_FRAME
      ? 0
      : currentFrame < TERTIARY_COPY_IN_END_FRAME
        ? tertiaryInProgress
        : 1 - tertiaryOutProgress,
    pointerEvents: currentFrame < TERTIARY_COPY_IN_START_FRAME || currentFrame >= TERTIARY_COPY_OUT_END_FRAME ? "none" : "auto",
  } as const;
  const quaternaryInProgress = Math.min(
    1,
    Math.max(0, (currentFrame - QUATERNARY_COPY_IN_START_FRAME) / (QUATERNARY_COPY_IN_END_FRAME - QUATERNARY_COPY_IN_START_FRAME)),
  );
  const quaternaryOutProgress = Math.min(
    1,
    Math.max(0, (currentFrame - QUATERNARY_COPY_OUT_START_FRAME) / (QUATERNARY_COPY_OUT_END_FRAME - QUATERNARY_COPY_OUT_START_FRAME)),
  );
  const quaternaryCopyStyle = {
    transform: `translate3d(${currentFrame < QUATERNARY_COPY_IN_END_FRAME ? (1 - quaternaryInProgress) * -SECONDARY_COPY_SWISH_DISTANCE : quaternaryOutProgress * SECONDARY_COPY_SWISH_DISTANCE}px, 0, 0) rotate(${currentFrame < QUATERNARY_COPY_IN_END_FRAME ? (1 - quaternaryInProgress) * -5 : quaternaryOutProgress * 5}deg) skewX(${currentFrame < QUATERNARY_COPY_IN_END_FRAME ? (1 - quaternaryInProgress) * -6 : quaternaryOutProgress * 6}deg)`,
    opacity: currentFrame < QUATERNARY_COPY_IN_START_FRAME
      ? 0
      : currentFrame < QUATERNARY_COPY_IN_END_FRAME
        ? quaternaryInProgress
        : 1 - quaternaryOutProgress,
    pointerEvents: currentFrame < QUATERNARY_COPY_IN_START_FRAME || currentFrame >= QUATERNARY_COPY_OUT_END_FRAME ? "none" : "auto",
  } as const;

  return (
    <>
      <main id="top" ref={mainRef} className={styles.betaPage} data-experience="saved" aria-label="ORBIQT beta landing page">
      <section ref={stageRef} data-beta-scene="hero" className={styles.scrollStage} aria-label="Scroll to move through the satellite video">
        <div ref={viewportRef} data-beta-viewport className={styles.viewport}>
          <video
            ref={videoRef}
            className={styles.video}
            src="/orbiqt-beta-hero.mp4"
            poster="/orbiqt-beta-hero-poster.jpg"
            preload="auto"
            muted
            playsInline
            aria-hidden="true"
            tabIndex={-1}
          />
          <div className={`${styles.heroOverlay} hero site-shell`} aria-label="ORBIQT hero introduction">
            <div className={`hero-copy ${styles.heroCopy}`}>
              <div className={styles.heroCopyMotion} style={copyMotionStyle}>
                <HeroTyping freeze={typingCompleted} />
                <p>AI-powered satellite communication prediction and pass forecasting for a smarter, connected world.</p>
                <SpecularButton
                  href="#solutions"
                  size="sm"
                  className="hero-specular"
                  lineColor="#fff1d6"
                  baseColor="#bc5312"
                  intensity={1.2}
                >
                  Explore Our Solutions <Arrow />
                </SpecularButton>
                <div className="trust"><i aria-hidden="true" />Trusted by operators and teams worldwide</div>
              </div>
            </div>
            <div className={`hero-copy ${styles.secondaryCopy}`} style={secondaryCopyStyle}>
              <h1 id="secondary-hero-title" className="display">
                Track Every Pass<span className="dot">.</span><br />
                Act in Real Time<span className="dot">.</span>
              </h1>
              <p className={styles.secondaryCopyBody}>Monitor visibility windows, communication timing, and ground-station readiness as they happen.</p>
            </div>
            <div className={`hero-copy ${styles.secondaryCopy}`} style={tertiaryCopyStyle}>
              <h1 id="tertiary-hero-title" className="display">
                See Disruptions Early<span className="dot">.</span><br />
                Respond Before They Impact<span className="dot">.</span>
              </h1>
              <p className={styles.secondaryCopyBody}>Forecast signal conditions, weather interference, and pass reliability before every critical contact window.</p>
            </div>
            <div className={`hero-copy ${styles.secondaryCopy}`} style={quaternaryCopyStyle}>
              <h1 id="quaternary-hero-title" className="display">
                Turn Space Data Into Decisions<span className="dot">.</span><br />
                Scale With Certainty<span className="dot">.</span>
              </h1>
              <p className={styles.secondaryCopyBody}>Transform orbital complexity into clear operational intelligence for faster, smarter satellite communication.</p>
            </div>
          </div>
        </div>
      </section>
      <BetaSolutions />
      <BetaFollowupVideo />
      <BetaGravityVideo />
      <BetaTransitionLight />
      </main>
      <BetaFooter />
    </>
  );
}
