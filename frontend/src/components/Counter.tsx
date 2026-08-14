"use client";

import { motion, useSpring, useTransform } from "motion/react";
import type { MotionValue } from "motion/react";
import type { CSSProperties } from "react";
import { useEffect } from "react";

import "./Counter.css";

type Place = number | ".";

type CounterProps = {
  value: number;
  fontSize?: number;
  padding?: number;
  places?: Place[];
  gap?: number;
  borderRadius?: number;
  horizontalPadding?: number;
  textColor?: string;
  fontWeight?: CSSProperties["fontWeight"];
  containerStyle?: CSSProperties;
  counterStyle?: CSSProperties;
  digitStyle?: CSSProperties;
  gradientHeight?: number;
  gradientFrom?: string;
  gradientTo?: string;
  topGradientStyle?: CSSProperties;
  bottomGradientStyle?: CSSProperties;
};

type NumberColumnProps = {
  motionValue: MotionValue<number>;
  number: number;
  height: number;
};

function NumberColumn({ motionValue, number, height }: NumberColumnProps) {
  const y = useTransform(motionValue, (latest) => {
    const placeValue = latest % 10;
    const offset = (10 + number - placeValue) % 10;
    let offsetY = offset * height;

    if (offset > 5) {
      offsetY -= 10 * height;
    }

    return offsetY;
  });

  return (
    <motion.span className="counter-number" style={{ y }}>
      {number}
    </motion.span>
  );
}

function normalizeNearInteger(value: number) {
  const nearest = Math.round(value);
  const tolerance = 1e-9 * Math.max(1, Math.abs(value));
  return Math.abs(value - nearest) < tolerance ? nearest : value;
}

function getValueRoundedToPlace(value: number, place: number) {
  return Math.floor(normalizeNearInteger(value / place));
}

function Digit({ place, value, height, digitStyle }: { place: Place; value: number; height: number; digitStyle?: CSSProperties }) {
  const isDecimal = place === ".";
  const valueRoundedToPlace = isDecimal ? 0 : getValueRoundedToPlace(value, place);
  const animatedValue = useSpring(valueRoundedToPlace);

  useEffect(() => {
    if (!isDecimal) {
      animatedValue.set(valueRoundedToPlace);
    }
  }, [animatedValue, isDecimal, valueRoundedToPlace]);

  if (place === ".") {
    return (
      <span className="counter-digit counter-decimal" style={{ height, ...digitStyle }}>
        .
      </span>
    );
  }

  return (
    <span className="counter-digit" style={{ height, ...digitStyle }}>
      {Array.from({ length: 10 }, (_, number) => (
        <NumberColumn key={number} motionValue={animatedValue} number={number} height={height} />
      ))}
    </span>
  );
}

function getDefaultPlaces(value: number): Place[] {
  const characters = value.toString();
  const decimalIndex = characters.indexOf(".");

  return [...characters].map((character, index) => {
    if (character === ".") {
      return ".";
    }

    if (decimalIndex === -1) {
      return 10 ** (characters.length - index - 1);
    }

    return index < decimalIndex
      ? 10 ** (decimalIndex - index - 1)
      : 10 ** -(index - decimalIndex);
  });
}

export default function Counter({
  value,
  fontSize = 100,
  padding = 0,
  places,
  gap = 8,
  borderRadius = 4,
  horizontalPadding = 8,
  textColor = "inherit",
  fontWeight = "inherit",
  containerStyle,
  counterStyle,
  digitStyle,
  gradientHeight = 16,
  gradientFrom = "black",
  gradientTo = "transparent",
  topGradientStyle,
  bottomGradientStyle,
}: CounterProps) {
  const height = fontSize + padding;
  const resolvedPlaces = places ?? getDefaultPlaces(value);
  const defaultCounterStyle: CSSProperties = {
    fontSize,
    gap,
    borderRadius,
    paddingLeft: horizontalPadding,
    paddingRight: horizontalPadding,
    color: textColor,
    fontWeight,
    direction: "ltr",
  };
  const defaultTopGradientStyle: CSSProperties = {
    height: gradientHeight,
    background: `linear-gradient(to bottom, ${gradientFrom}, ${gradientTo})`,
  };
  const defaultBottomGradientStyle: CSSProperties = {
    height: gradientHeight,
    background: `linear-gradient(to top, ${gradientFrom}, ${gradientTo})`,
  };

  return (
    <span className="counter-container" style={containerStyle}>
      <span className="counter-counter" style={{ ...defaultCounterStyle, ...counterStyle }}>
        {resolvedPlaces.map((place, index) => (
          <Digit key={`${place}-${index}`} place={place} value={value} height={height} digitStyle={digitStyle} />
        ))}
      </span>
      <span className="gradient-container" aria-hidden="true">
        <span className="top-gradient" style={topGradientStyle ?? defaultTopGradientStyle} />
        <span className="bottom-gradient" style={bottomGradientStyle ?? defaultBottomGradientStyle} />
      </span>
    </span>
  );
}

export type { CounterProps, Place };
