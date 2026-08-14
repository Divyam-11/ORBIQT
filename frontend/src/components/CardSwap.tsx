"use client";

import {
  Children,
  cloneElement,
  forwardRef,
  isValidElement,
  useEffect,
  useMemo,
  useRef,
  type CSSProperties,
  type HTMLAttributes,
  type Ref,
  type ReactElement,
  type ReactNode,
} from "react";
import gsap from "gsap";

import "./CardSwap.css";

type CardProps = HTMLAttributes<HTMLDivElement> & {
  customClass?: string;
};

export const Card = forwardRef<HTMLDivElement, CardProps>(function Card(
  { customClass = "", className = "", ...rest },
  ref,
) {
  return <div ref={ref} {...rest} className={`card ${customClass} ${className}`.trim()} />;
});

type CardSwapProps = {
  children: ReactNode;
  width?: number | string;
  height?: number | string;
  cardDistance?: number;
  verticalDistance?: number;
  delay?: number;
  pauseOnHover?: boolean;
  onCardClick?: (index: number) => void;
  skewAmount?: number;
  easing?: "linear" | "elastic";
};

type Slot = {
  x: number;
  y: number;
  z: number;
  zIndex: number;
};

const makeSlot = (index: number, distanceX: number, distanceY: number, total: number): Slot => ({
  x: index * distanceX,
  y: -index * distanceY,
  z: -index * distanceX * 1.5,
  zIndex: total - index,
});

function placeNow(element: HTMLDivElement | null, slot: Slot, skew: number) {
  if (!element) return;

  gsap.set(element, {
    x: slot.x,
    y: slot.y,
    z: slot.z,
    xPercent: -50,
    yPercent: -50,
    skewY: skew,
    transformOrigin: "center center",
    zIndex: slot.zIndex,
    force3D: true,
  });
}

export default function CardSwap({
  children,
  width = 500,
  height = 400,
  cardDistance = 60,
  verticalDistance = 70,
  delay = 5000,
  pauseOnHover = false,
  onCardClick,
  skewAmount = 6,
  easing = "elastic",
}: CardSwapProps) {
  const childArray = useMemo(() => Children.toArray(children), [children]);
  const childCount = childArray.length;
  const refs = useMemo<Array<HTMLDivElement | null>>(
    () => Array.from({ length: childCount }, () => null),
    [childCount],
  );
  const order = useRef(Array.from({ length: childArray.length }, (_, index) => index));
  const timelineRef = useRef<gsap.core.Timeline | null>(null);
  const intervalRef = useRef<number | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const total = refs.length;
    if (total < 1) return undefined;

    refs.forEach((ref, index) => placeNow(ref, makeSlot(index, cardDistance, verticalDistance, total), skewAmount));
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return undefined;

    const config = easing === "elastic"
      ? {
          ease: "elastic.out(0.6,0.9)",
          durDrop: 1.35,
          durMove: 1.35,
          durReturn: 1.35,
          promoteOverlap: 0.72,
          returnDelay: 0.05,
        }
      : {
          ease: "power1.inOut",
          durDrop: 0.8,
          durMove: 0.8,
          durReturn: 0.8,
          promoteOverlap: 0.45,
          returnDelay: 0.2,
        };

    const swap = () => {
      if (order.current.length < 2) return;

      const [front, ...rest] = order.current;
      const frontElement = refs[front];
      if (!frontElement) return;

      const timeline = gsap.timeline();
      timelineRef.current = timeline;
      timeline.to(frontElement, { y: "+=500", duration: config.durDrop, ease: config.ease });
      timeline.addLabel("promote", `-=${config.durDrop * config.promoteOverlap}`);

      rest.forEach((index, restIndex) => {
        const element = refs[index];
        if (!element) return;
        const slot = makeSlot(restIndex, cardDistance, verticalDistance, total);
        timeline.set(element, { zIndex: slot.zIndex }, "promote");
        timeline.to(element, {
          x: slot.x,
          y: slot.y,
          z: slot.z,
          duration: config.durMove,
          ease: config.ease,
        }, `promote+=${restIndex * 0.12}`);
      });

      const backSlot = makeSlot(total - 1, cardDistance, verticalDistance, total);
      timeline.addLabel("return", `promote+=${config.durMove * config.returnDelay}`);
      timeline.call(() => gsap.set(frontElement, { zIndex: backSlot.zIndex }), undefined, "return");
      timeline.to(frontElement, {
        x: backSlot.x,
        y: backSlot.y,
        z: backSlot.z,
        duration: config.durReturn,
        ease: config.ease,
      }, "return");
      timeline.call(() => {
        order.current = [...rest, front];
      });
    };

    swap();
    intervalRef.current = window.setInterval(swap, delay);

    if (pauseOnHover) {
      const node = containerRef.current;
      const pause = () => {
        timelineRef.current?.pause();
        if (intervalRef.current !== null) window.clearInterval(intervalRef.current);
      };
      const resume = () => {
        timelineRef.current?.play();
        intervalRef.current = window.setInterval(swap, delay);
      };

      node?.addEventListener("mouseenter", pause);
      node?.addEventListener("mouseleave", resume);

      return () => {
        node?.removeEventListener("mouseenter", pause);
        node?.removeEventListener("mouseleave", resume);
        if (intervalRef.current !== null) window.clearInterval(intervalRef.current);
        timelineRef.current?.kill();
      };
    }

    return () => {
      if (intervalRef.current !== null) window.clearInterval(intervalRef.current);
      timelineRef.current?.kill();
    };
  }, [cardDistance, delay, easing, pauseOnHover, refs, skewAmount, verticalDistance]);

  const renderedCards = childArray.map((child, index) => {
    if (!isValidElement<CardProps>(child)) return child;

    const card = child as ReactElement<CardProps & { ref?: Ref<HTMLDivElement> }>;
    const childStyle = (card.props.style ?? {}) as CSSProperties;
    return cloneElement(card, {
      key: index,
      ref: (element: HTMLDivElement | null) => {
        refs[index] = element;
      },
      style: { width, height, ...childStyle },
      onClick: (event) => {
        card.props.onClick?.(event);
        onCardClick?.(index);
      },
    });
  });

  return (
    <div
      ref={containerRef}
      className="card-swap-container"
      style={{ width, height }}
    >
      {renderedCards}
    </div>
  );
}

export type { CardProps, CardSwapProps };
