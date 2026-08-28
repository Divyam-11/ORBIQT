"use client";

import { useEffect, type RefObject } from "react";
import { getSceneTransition } from "./sceneTransition";
import { paintTransitionLight } from "./transitionLight";

const OWNED_PROPERTIES = ["--handoff-x", "--handoff-y", "--handoff-rotation", "--handoff-scale", "--handoff-clip"];

/** Choreograph only the natural handover between sticky scenes; their scroll clocks never change. */
export default function useBetaSceneTransitions(rootRef: RefObject<HTMLElement | null>, enabled = true) {
  useEffect(() => {
    const root = rootRef.current;
    if (!root || !enabled || !CSS.supports("clip-path", "polygon(0% 0%, 100% 0%, 100% 100%, 0% 100%)")) return;

    const scenes = Array.from(root.querySelectorAll<HTMLElement>("[data-beta-scene]"))
      .map((section) => ({ section, viewport: section.querySelector<HTMLElement>("[data-beta-viewport]") }))
      .filter((scene): scene is { section: HTMLElement; viewport: HTMLElement } => !!scene.viewport);
    const staticLayout = window.matchMedia("(prefers-reduced-motion: reduce), (max-height: 560px)");
    const lightCanvas = root.querySelector<HTMLCanvasElement>("[data-beta-transition-light]");
    const lightContext = lightCanvas?.getContext("2d");
    let frame = 0;
    let lightAnimationFrame = 0;
    let lastLightPaint = 0;
    let paintingLightAnimation = false;
    let active = -1;

    const reset = () => {
      cancelAnimationFrame(lightAnimationFrame);
      lightAnimationFrame = 0;
      lastLightPaint = 0;
      if (lightCanvas?.dataset.active === "true") {
        delete lightCanvas.dataset.active;
        lightContext?.clearRect(0, 0, lightCanvas.width, lightCanvas.height);
      }
      if (active < 0) return;
      for (const scene of [scenes[active], scenes[active + 1]]) {
        delete scene.section.dataset.handoff;
        delete scene.viewport.dataset.handoff;
        OWNED_PROPERTIES.forEach((property) => scene.viewport.style.removeProperty(property));
      }
      active = -1;
    };

    const paint = (animationTime = performance.now() / 1000) => {
      frame = 0;
      if (staticLayout.matches) return;

      // Read untransformed section geometry, not the moving scene's bounding box.
      const bounds = scenes.map(({ section, viewport }) => ({
        top: section.getBoundingClientRect().top,
        height: viewport.offsetHeight,
        width: viewport.clientWidth,
      }));
      const next = bounds.findIndex((scene, index) => index > 0 && scene.top > 0 && scene.top < bounds[index - 1].height);
      const boundary = next - 1;
      if (boundary !== active) reset();
      if (next < 1) return;
      active = boundary;

      const outgoing = scenes[boundary];
      const incoming = scenes[next];
      const { height, width } = bounds[boundary];
      const incomingTop = bounds[next].top;
      const progress = 1 - incomingTop / height;
      const direction = boundary % 2 === 0 ? 1 : -1;
      const motion = getSceneTransition(progress, direction);

      outgoing.section.dataset.handoff = outgoing.viewport.dataset.handoff = "out";
      incoming.section.dataset.handoff = incoming.viewport.dataset.handoff = "in";

      // Counter the normal vertical handover, then travel along alternating diagonals.
      // No negative margins, extra scroll distance, cloned videos, or wheel interception.
      outgoing.viewport.style.setProperty("--handoff-x", `${motion.outgoingX * width}px`);
      outgoing.viewport.style.setProperty("--handoff-y", `${height - incomingTop + motion.outgoingY * height}px`);
      outgoing.viewport.style.setProperty("--handoff-rotation", `${motion.outgoingRotation}deg`);
      outgoing.viewport.style.setProperty("--handoff-scale", String(motion.outgoingScale));
      outgoing.viewport.style.setProperty("--handoff-clip", motion.clipPath);

      incoming.viewport.style.setProperty("--handoff-x", `${motion.incomingX * width}px`);
      incoming.viewport.style.setProperty("--handoff-y", `${-incomingTop + motion.incomingY * height}px`);
      incoming.viewport.style.setProperty("--handoff-rotation", `${motion.incomingRotation}deg`);
      incoming.viewport.style.setProperty("--handoff-scale", String(motion.incomingScale));

      if (lightCanvas && lightContext) {
        lightCanvas.dataset.active = "true";
        lightCanvas.style.width = `${width}px`;
        lightCanvas.style.height = `${height}px`;
        paintTransitionLight(lightContext, width, height, progress, direction, window.devicePixelRatio, animationTime);
      }
      if (!paintingLightAnimation) startLightAnimation();
    };

    const animateLight = (timestamp: number) => {
      lightAnimationFrame = 0;
      if (staticLayout.matches || document.hidden || !lightCanvas?.dataset.active) return;
      if (timestamp - lastLightPaint < 1000 / 30) {
        lightAnimationFrame = requestAnimationFrame(animateLight);
        return;
      }
      lastLightPaint = timestamp;
      paintingLightAnimation = true;
      paint(timestamp / 1000);
      paintingLightAnimation = false;
      if (lightCanvas?.dataset.active && !lightAnimationFrame) lightAnimationFrame = requestAnimationFrame(animateLight);
    };

    const startLightAnimation = () => {
      if (!lightAnimationFrame && lightCanvas?.dataset.active && !staticLayout.matches && !document.hidden) {
        lightAnimationFrame = requestAnimationFrame(animateLight);
      }
    };

    const schedule = () => {
      // paint takes seconds; rAF supplies milliseconds. Keep both clocks consistent.
      if (!frame && !staticLayout.matches) frame = requestAnimationFrame(() => paint());
    };
    const configure = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      reset();
      root.dataset.sceneTransitions = String(!staticLayout.matches);
      if (staticLayout.matches && lightCanvas) {
        lightCanvas.width = 1;
        lightCanvas.height = 1;
      }
      schedule();
    };

    const observer = new ResizeObserver(schedule);
    scenes.forEach(({ section }) => observer.observe(section));
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    document.addEventListener("visibilitychange", schedule);
    staticLayout.addEventListener("change", configure);
    configure();

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      document.removeEventListener("visibilitychange", schedule);
      staticLayout.removeEventListener("change", configure);
      reset();
      delete root.dataset.sceneTransitions;
    };
  }, [rootRef, enabled]);
}
