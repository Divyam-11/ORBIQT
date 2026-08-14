"use client";

import type { ReactElement } from "react";

import "./GlassIcons.css";

type GlassIconsItem = {
  icon: ReactElement;
  color: string;
  label: string;
  customClass?: string;
};

type GlassIconsProps = {
  items: GlassIconsItem[];
  className?: string;
};

const GRADIENTS: Record<string, string> = {
  blue: "linear-gradient(135deg, hsl(223 90% 50%), hsl(208 90% 50%))",
  purple: "linear-gradient(135deg, hsl(283 90% 50%), hsl(268 90% 50%))",
  red: "linear-gradient(135deg, hsl(3 90% 50%), hsl(348 90% 50%))",
  indigo: "linear-gradient(135deg, hsl(253 90% 50%), hsl(238 90% 50%))",
  orange: "linear-gradient(135deg, #f2791b, #9d3e0d)",
  green: "linear-gradient(135deg, hsl(123 90% 40%), hsl(108 90% 40%))",
};

export default function GlassIcons({ items, className = "" }: GlassIconsProps) {
  return (
    <div className={`icon-btns ${className}`.trim()}>
      {items.map((item) => (
        <button key={item.label} className={`icon-btn ${item.customClass ?? ""}`.trim()} type="button" aria-label={item.label}>
          <span className="icon-btn__back" style={{ background: GRADIENTS[item.color] ?? item.color }} />
          <span className="icon-btn__front">
            <span className="icon-btn__icon" aria-hidden="true">{item.icon}</span>
          </span>
          <span className="icon-btn__label">{item.label}</span>
        </button>
      ))}
    </div>
  );
}

export type { GlassIconsItem, GlassIconsProps };
