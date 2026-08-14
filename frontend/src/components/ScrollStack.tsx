"use client";

import Lenis from "lenis";
import type { ReactNode } from "react";
import { useCallback, useLayoutEffect, useRef } from "react";

import "./ScrollStack.css";

type ScrollStackItemProps = {
  children: ReactNode;
  itemClassName?: string;
};

type ScrollStackProps = {
  children: ReactNode;
  className?: string;
  itemDistance?: number;
  itemScale?: number;
  itemStackDistance?: number;
  stackPosition?: string;
  scaleEndPosition?: string;
  baseScale?: number;
  rotationAmount?: number;
  blurAmount?: number;
  onStackComplete?: () => void;
  autoScroll?: boolean;
  autoScrollSpeed?: number;
  autoScrollPause?: number;
  autoScrollLoop?: boolean;
  pauseOnHover?: boolean;
};

export function ScrollStackItem({ children, itemClassName = "" }: ScrollStackItemProps) {
  return <div className={`scroll-stack-card ${itemClassName}`.trim()}>{children}</div>;
}

function parsePosition(value: string, containerHeight: number) {
  if (value.endsWith("%")) return (Number.parseFloat(value) / 100) * containerHeight;
  return Number.parseFloat(value) || 0;
}

function progressBetween(value: number, start: number, end: number) {
  if (value <= start) return 0;
  if (value >= end) return 1;
  return (value - start) / (end - start);
}

export default function ScrollStack({
  children,
  className = "",
  itemDistance = 54,
  itemScale = 0.025,
  itemStackDistance = 34,
  stackPosition = "18%",
  scaleEndPosition = "8%",
  baseScale = 0.94,
  rotationAmount = 0,
  blurAmount = 0,
  onStackComplete,
  autoScroll = false,
  autoScrollSpeed = 18,
  autoScrollPause = 1600,
  autoScrollLoop = true,
  pauseOnHover = true,
}: ScrollStackProps) {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const cardsRef = useRef<HTMLElement[]>([]);
  const lenisRef = useRef<Lenis | null>(null);
  const animationFrameRef = useRef<number | null>(null);
  const lastTransformsRef = useRef(new Map<number, string>());
  const isUpdatingRef = useRef(false);
  const stackCompletedRef = useRef(false);
  const autoHoverRef = useRef(false);
  const autoInteractionUntilRef = useRef(0);
  const autoHoldUntilRef = useRef(0);
  const autoLastTimeRef = useRef<number | null>(null);
  const autoDirectionRef = useRef<1 | -1>(1);

  const updateCardTransforms = useCallback(() => {
    const scroller = scrollerRef.current;
    if (!scroller || !cardsRef.current.length || isUpdatingRef.current) return;

    isUpdatingRef.current = true;
    const scrollTop = scroller.scrollTop;
    const containerHeight = scroller.clientHeight;
    const stackPositionPx = parsePosition(stackPosition, containerHeight);
    const scaleEndPositionPx = parsePosition(scaleEndPosition, containerHeight);
    const endElement = scroller.querySelector<HTMLElement>(".scroll-stack-end");
    const pinEnd = (endElement?.offsetTop ?? scroller.scrollHeight) - containerHeight / 2;
    let topCardIndex = 0;

    cardsRef.current.forEach((card, index) => {
      const cardTop = card.offsetTop;
      const triggerStart = cardTop - stackPositionPx - itemStackDistance * index;
      if (scrollTop >= triggerStart) topCardIndex = index;
    });

    cardsRef.current.forEach((card, index) => {
      const cardTop = card.offsetTop;
      const triggerStart = cardTop - stackPositionPx - itemStackDistance * index;
      const triggerEnd = cardTop - scaleEndPositionPx;
      const scaleProgress = progressBetween(scrollTop, triggerStart, triggerEnd);
      const targetScale = baseScale + index * itemScale;
      const scale = 1 - scaleProgress * (1 - targetScale);
      const rotation = rotationAmount * index * scaleProgress;
      const isPinned = scrollTop >= triggerStart && scrollTop <= pinEnd;
      const translateY = isPinned
        ? scrollTop - cardTop + stackPositionPx + itemStackDistance * index
        : scrollTop > pinEnd
          ? pinEnd - cardTop + stackPositionPx + itemStackDistance * index
          : 0;
      const blur = blurAmount * Math.max(0, topCardIndex - index);
      const transform = `translate3d(0, ${Math.round(translateY * 100) / 100}px, 0) scale(${Math.round(scale * 1000) / 1000}) rotate(${Math.round(rotation * 100) / 100}deg)`;
      const filter = blur > 0 ? `blur(${Math.round(blur * 100) / 100}px)` : "";
      const cacheKey = `${transform}|${filter}`;

      if (lastTransformsRef.current.get(index) !== cacheKey) {
        card.style.transform = transform;
        card.style.filter = filter;
        lastTransformsRef.current.set(index, cacheKey);
      }

      if (index === cardsRef.current.length - 1) {
        const complete = scrollTop >= triggerStart && scrollTop <= pinEnd;
        if (complete && !stackCompletedRef.current) {
          stackCompletedRef.current = true;
          onStackComplete?.();
        } else if (!complete) {
          stackCompletedRef.current = false;
        }
      }
    });

    isUpdatingRef.current = false;
  }, [baseScale, blurAmount, itemScale, itemStackDistance, onStackComplete, rotationAmount, scaleEndPosition, stackPosition]);

  useLayoutEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;

    const cards = Array.from(scroller.querySelectorAll<HTMLElement>(".scroll-stack-card"));
    cardsRef.current = cards;
    const transformsCache = lastTransformsRef.current;
    transformsCache.clear();

    cards.forEach((card, index) => {
      if (index < cards.length - 1) card.style.marginBottom = `${itemDistance}px`;
      card.style.willChange = "transform, filter";
      card.style.transformOrigin = "top center";
      card.style.backfaceVisibility = "hidden";
      card.style.transform = "translateZ(0)";
      card.style.perspective = "1000px";
    });

    const content = scroller.querySelector<HTMLElement>(".scroll-stack-inner");
    if (content) {
      lenisRef.current = new Lenis({
        wrapper: scroller,
        content,
        duration: 1.05,
        easing: (value: number) => Math.min(1, 1.001 - 2 ** (-10 * value)),
        smoothWheel: true,
        lerp: 0.1,
        syncTouch: true,
      });
      lenisRef.current.on("scroll", updateCardTransforms);
    }

    const raf = (time: number) => {
      lenisRef.current?.raf(time);

      if (autoScroll && lenisRef.current && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const lastTime = autoLastTimeRef.current ?? time;
        const deltaSeconds = Math.min(Math.max((time - lastTime) / 1000, 0), 0.05);
        autoLastTimeRef.current = time;
        const maxScroll = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
        const isPaused = (pauseOnHover && autoHoverRef.current) || time < autoInteractionUntilRef.current || time < autoHoldUntilRef.current;

        if (!isPaused && maxScroll > 1) {
          const nextScroll = scroller.scrollTop + autoDirectionRef.current * Math.max(0, autoScrollSpeed) * deltaSeconds;
          if (autoDirectionRef.current > 0 && nextScroll >= maxScroll - 1) {
            lenisRef.current.scrollTo(maxScroll, { immediate: true });
            autoHoldUntilRef.current = time + Math.max(0, autoScrollPause);
            if (autoScrollLoop) autoDirectionRef.current = -1;
          } else if (autoDirectionRef.current < 0 && nextScroll <= 1) {
            lenisRef.current.scrollTo(0, { immediate: true });
            autoHoldUntilRef.current = time + Math.max(0, autoScrollPause);
            if (autoScrollLoop) autoDirectionRef.current = 1;
            stackCompletedRef.current = false;
          } else {
            lenisRef.current.scrollTo(nextScroll, { immediate: true });
          }
        }
      } else {
        autoLastTimeRef.current = time;
      }

      updateCardTransforms();
      animationFrameRef.current = window.requestAnimationFrame(raf);
    };

    const pauseForInteraction = () => {
      autoInteractionUntilRef.current = performance.now() + 2400;
    };
    const onPointerEnter = () => { autoHoverRef.current = true; };
    const onPointerLeave = () => { autoHoverRef.current = false; };
    scroller.addEventListener("pointerenter", onPointerEnter);
    scroller.addEventListener("pointerleave", onPointerLeave);
    scroller.addEventListener("wheel", pauseForInteraction, { passive: true });
    scroller.addEventListener("touchstart", pauseForInteraction, { passive: true });
    scroller.addEventListener("pointerdown", pauseForInteraction, { passive: true });

    updateCardTransforms();
    animationFrameRef.current = window.requestAnimationFrame(raf);

    return () => {
      if (animationFrameRef.current !== null) window.cancelAnimationFrame(animationFrameRef.current);
      lenisRef.current?.destroy();
      lenisRef.current = null;
      scroller.removeEventListener("pointerenter", onPointerEnter);
      scroller.removeEventListener("pointerleave", onPointerLeave);
      scroller.removeEventListener("wheel", pauseForInteraction);
      scroller.removeEventListener("touchstart", pauseForInteraction);
      scroller.removeEventListener("pointerdown", pauseForInteraction);
      cardsRef.current = [];
      transformsCache.clear();
      stackCompletedRef.current = false;
      isUpdatingRef.current = false;
      autoLastTimeRef.current = null;
      autoDirectionRef.current = 1;
    };
  }, [autoScroll, autoScrollLoop, autoScrollPause, autoScrollSpeed, itemDistance, pauseOnHover, updateCardTransforms]);

  return (
    <div className={`scroll-stack-scroller ${className}`.trim()} ref={scrollerRef}>
      <div className="scroll-stack-inner">
        {children}
        <div className="scroll-stack-end" aria-hidden="true" />
      </div>
    </div>
  );
}

export type { ScrollStackItemProps, ScrollStackProps };
