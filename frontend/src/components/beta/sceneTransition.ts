const clamp = (value: number) => Math.min(1, Math.max(0, value));

export function getSceneEdge(progress: number, x: number, direction: 1 | -1) {
  const t = clamp(progress);
  const eased = t * t * (3 - 2 * t);
  const directedX = direction === 1 ? x : 1 - x;
  const bow = Math.sin(Math.PI * t) * Math.sin(directedX * Math.PI * 1.5 + t * Math.PI) * 0.085;
  return 1.42 - eased * 1.84 + (0.5 - directedX) * 0.68 + bow;
}

export function getLightStreamPoint(progress: number, direction: 1 | -1, position: number, spread: number, phase: number) {
  const t = clamp(progress);
  const x = direction === 1 ? position : 1 - position;
  const wave = Math.sin(position * Math.PI * 2 + phase + t * 3.5) * spread
    * (0.55 + Math.sin(position * Math.PI) ** 2 * 0.45);
  return { x, y: getSceneEdge(t, x, direction) + wave };
}

export function getTransitionLightOpacity(progress: number) {
  const ease = (value: number) => { const t = clamp(value); return t * t * (3 - 2 * t); };
  return ease(progress / 0.13) * ease((1 - progress) / 0.13);
}

/** A scroll-position-only curve: reversing the scroll retraces exactly the same edge. */
export function getSceneTransition(progress: number, direction: 1 | -1) {
  const t = clamp(progress);
  const eased = t * t * (3 - 2 * t);
  const points = ["0% 0%", "100% 0%"];

  // A broad diagonal with a restrained liquid bow, not a repeating wave effect.
  for (let index = 32; index >= 0; index -= 1) {
    const x = index / 32;
    const edge = clamp(getSceneEdge(t, x, direction));
    points.push(`${(x * 100).toFixed(3)}% ${(edge * 100).toFixed(3)}%`);
  }

  return {
    eased,
    clipPath: `polygon(${points.join(", ")})`,
    outgoingX: -direction * eased * 0.075,
    outgoingY: -eased * 0.055,
    outgoingRotation: -direction * eased * 2.4,
    outgoingScale: 1 - eased * 0.055,
    incomingX: direction * (1 - eased) * 0.035,
    incomingY: (1 - eased) * 0.025,
    incomingRotation: direction * (1 - eased) * 1.6,
    incomingScale: 1 + (1 - eased) * 0.19,
  };
}
