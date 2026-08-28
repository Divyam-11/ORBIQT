"use client";

import { useEffect, useRef, type CSSProperties } from "react";
import { Building2, FlaskConical, Plane, RadioTower, Rocket, Satellite } from "lucide-react";

import TiltedCard from "@/components/TiltedCard";

import styles from "./BetaFollowupVideo.module.css";

const VIDEO_FPS = 24;
const AUDIENCES = [
  { icon: Satellite, label: "Satellite Operators", body: "Plan every pass with clearer visibility." },
  { icon: RadioTower, label: "Ground Stations", body: "Schedule contacts with confidence." },
  { icon: Building2, label: "Defense & Gov", body: "Operate critical links with resilient data." },
  { icon: FlaskConical, label: "Research Teams", body: "Explore orbital signals with context." },
  { icon: Plane, label: "Maritime & Aviation", body: "Stay connected across moving coverage." },
  { icon: Rocket, label: "Mission Control", body: "Turn every contact window into an actionable plan." },
] as const;

const clamp = (value: number) => Math.min(1, Math.max(0, value));
const ease = (value: number) => {
  const t = clamp(value);
  return t * t * (3 - 2 * t);
};

export default function BetaFollowupVideo() {
  const stageRef = useRef<HTMLElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const headingRef = useRef<HTMLDivElement | null>(null);
  const cardsRef = useRef<Array<HTMLElement | null>>([]);

  useEffect(() => {
    const stage = stageRef.current;
    const viewport = viewportRef.current;
    const video = videoRef.current;
    if (!stage || !viewport || !video) return;

    const staticLayout = window.matchMedia("(prefers-reduced-motion: reduce), (max-height: 560px)");
    let animationFrame = 0;
    let cardDistance = 0;
    let paintedProgress = -1;

    const updateScene = () => {
      animationFrame = 0;
      if (staticLayout.matches) return;

      const scrollDistance = Math.max(stage.offsetHeight - viewport.offsetHeight, 1);
      const top = stage.getBoundingClientRect().top;
      const progress = clamp(-top / scrollDistance);

      if (video.readyState >= 1 && Number.isFinite(video.duration)) {
        const time = progress * Math.max(0, video.duration - 1 / VIDEO_FPS);
        if (!video.seeking && Math.abs(video.currentTime - time) > 1 / 60) video.currentTime = time;
      }

      if (progress === paintedProgress) return;
      paintedProgress = progress;

      const timeline = progress * Math.max(AUDIENCES.length - 1, 1);
      cardsRef.current.forEach((card, index) => {
        if (!card) return;
        const slot = index - timeline;
        const absoluteSlot = Math.abs(slot);
        const visible = absoluteSlot <= 1.45;
        const side = clamp(absoluteSlot / 1.4);
        const opacity = visible ? 1 - side * 0.62 : 0;
        const y = Math.pow(Math.min(absoluteSlot, 1.5), 1.3) * (viewport.clientWidth < 900 ? 24 : 34) + (slot < 0 ? 4 : 0);
        const centered = absoluteSlot <= 0.18;
        card.style.transform = `translate(-50%, -50%) translate3d(${slot * cardDistance}px, ${y}px, ${-absoluteSlot * (viewport.clientWidth < 900 ? 115 : 160)}px) rotateZ(${slot * (viewport.clientWidth < 900 ? 7 : 9)}deg) scale(${1 - side * 0.14})`;
        card.style.opacity = String(opacity);
        card.style.visibility = visible ? "visible" : "hidden";
        card.style.filter = `brightness(${1 - side * 0.42}) blur(${Math.min(side * 1.5, 1.5)}px)`;
        card.style.zIndex = String(centered ? 4 : visible ? 3 : 1);
        card.dataset.centered = String(centered);
        card.dataset.position = slot < -0.18 ? "left" : slot > 0.18 ? "right" : "center";
        card.inert = !centered;
      });

      if (headingRef.current) {
        const entrance = ease(progress / 0.1);
        const exit = ease((progress - 0.94) / 0.06);
        headingRef.current.style.opacity = String(entrance * (1 - exit));
        headingRef.current.style.transform = `translate3d(0, ${(1 - entrance) * 32 - exit * 24}px, 0)`;
      }
    };

    const scheduleUpdate = () => {
      if (!animationFrame) animationFrame = window.requestAnimationFrame(updateScene);
    };

    const configure = () => {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = 0;
      paintedProgress = -1;
      stage.dataset.enhanced = String(!staticLayout.matches);
      if (staticLayout.matches) {
        video.pause();
        headingRef.current?.removeAttribute("style");
        cardsRef.current.forEach((card) => {
          if (!card) return;
          card.removeAttribute("style");
          delete card.dataset.centered;
          delete card.dataset.position;
          card.inert = false;
        });
        return;
      }
      cardDistance = Math.min(viewport.clientWidth * (viewport.clientWidth < 900 ? 0.56 : 0.34), 620);
      updateScene();
    };

    configure();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", configure);
    video.addEventListener("loadedmetadata", scheduleUpdate);
    video.addEventListener("loadeddata", scheduleUpdate);
    video.addEventListener("seeked", scheduleUpdate);
    staticLayout.addEventListener("change", configure);

    return () => {
      window.cancelAnimationFrame(animationFrame);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", configure);
      video.removeEventListener("loadedmetadata", scheduleUpdate);
      video.removeEventListener("loadeddata", scheduleUpdate);
      video.removeEventListener("seeked", scheduleUpdate);
      staticLayout.removeEventListener("change", configure);
    };
  }, []);

  return (
    <section id="insights" ref={stageRef} data-beta-scene="dish" className={styles.section} aria-labelledby="beta-audiences-title" style={{ "--audience-count": AUDIENCES.length } as CSSProperties}>
      <div ref={viewportRef} data-beta-viewport className={styles.viewport}>
        <video
          ref={videoRef}
          className={styles.video}
          src="/orbiqt-beta-followup.mp4"
          poster="/orbiqt-beta-followup-poster.jpg"
          preload="auto"
          muted
          playsInline
          aria-hidden="true"
          tabIndex={-1}
        />
        <div className={styles.scrim} aria-hidden="true" />
        <div className={styles.overlay}>
          <div ref={headingRef} className={styles.heading}>
            <div className="eyebrow">WHO WE SERVE</div>
            <h2 id="beta-audiences-title" className="display">
              Powering missions<br />across the globe<span className="dot">.</span>
            </h2>
          </div>
          <div className={styles.cards} aria-label="Industries and teams served by ORBIQT">
            {AUDIENCES.map(({ icon: Icon, label, body }, index) => (
              <article
                key={label}
                className={styles.card}
                ref={(element) => { cardsRef.current[index] = element; }}
                aria-labelledby={`beta-audience-${index}`}
              >
                <TiltedCard
                  className={styles.cardTilt}
                  containerHeight="100%"
                  containerWidth="100%"
                  imageHeight="100%"
                  imageWidth="100%"
                  rotateAmplitude={8}
                  scaleOnHover={1.035}
                  showMobileWarning={false}
                  showTooltip={false}
                  displayOverlayContent
                >
                  <div className={`audience-card ${styles.cardSurface}`}>
                    <div className="audience-card-top">
                      <div className="audience-card-icon" aria-hidden="true"><Icon size={21} strokeWidth={1.6} /></div>
                      <span className="audience-card-number">{String(index + 1).padStart(2, "0")}</span>
                      <span className="audience-card-status"><i /> ACTIVE</span>
                    </div>
                    <div className="audience-card-copy">
                      <h3 id={`beta-audience-${index}`}>{label}</h3>
                      <p>{body}</p>
                    </div>
                    <span className="audience-card-orbit" aria-hidden="true" />
                  </div>
                </TiltedCard>
              </article>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
