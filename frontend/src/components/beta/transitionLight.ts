import { getLightStreamPoint, getSceneTransition, getTransitionLightOpacity } from "./sceneTransition";

const hash = (x: number, y: number) => {
  const value = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return value - Math.floor(value);
};
const fade = (t: number) => t * t * (3 - 2 * t);

const noise2 = (x: number, y: number) => {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const fx = fade(x - ix);
  const fy = fade(y - iy);
  const a = hash(ix, iy);
  const b = hash(ix + 1, iy);
  const c = hash(ix, iy + 1);
  const d = hash(ix + 1, iy + 1);
  const top = a + (b - a) * fx;
  return top + (c + (d - c) * fx - top) * fy;
};

const fbm = (x: number, y: number) =>
  noise2(x, y) * 0.55 + noise2(x * 2.03, y * 2.03) * 0.28 + noise2(x * 4.11, y * 4.11) * 0.17;

/** Divergence-free field, so drifting sparks curl instead of flying off straight. */
const curl = (x: number, y: number) => {
  const e = 0.09;
  const dx = fbm(x + e, y) - fbm(x - e, y);
  const dy = fbm(x, y + e) - fbm(x, y - e);
  return { x: dy / (2 * e), y: -dx / (2 * e) };
};

const rand = (seed: number) => hash(seed * 1.618, seed * 0.317 + 4.2);

// The sling-ring spray: shards stream along the rim and are flung off it.
const SHARDS = Array.from({ length: 400 }, (_, index) => ({
  anchor: rand(index + 3),
  travel: 0.05 + rand(index + 41) * 0.16,
  speed: 0.55 + rand(index + 79) * 1.15,
  lift: 0.25 + rand(index + 127) ** 2 * 2.6,
  length: 0.35 + rand(index + 181) * 1.5,
  width: 0.4 + rand(index + 233) * 0.9,
  seed: rand(index + 281) * 80,
  side: index % 2 ? 1 : -1,
  // A few shards are thrown much further than the rest.
  flare: rand(index + 337) > 0.93,
}));

// Accretion band: matter shearing along the rim, stretched by its own orbit.
const STREAKS = Array.from({ length: 84 }, (_, index) => ({
  anchor: rand(index + 401),
  travel: 0.09 + rand(index + 433) * 0.2,
  span: 0.035 + rand(index + 467) * 0.11,
  offset: (rand(index + 503) - 0.5) * 2,
  fadePhase: rand(index + 541) * Math.PI * 2,
  width: 0.5 + rand(index + 577) * 1.6,
}));

// Satellites: a handful of bright bodies tracking the rim, each with a lens glint.
const SATELLITES = Array.from({ length: 7 }, (_, index) => ({
  anchor: rand(index + 601),
  travel: 0.055 + rand(index + 631) * 0.075,
  offset: (rand(index + 659) - 0.5) * 1.6,
  glint: 0.7 + rand(index + 691) * 0.7,
}));

const WHITE = "255, 249, 236";
const GOLD = "255, 212, 128";
const AMBER = "242, 121, 27";
const DEEP = "182, 62, 4";

/**
 * A sling-ring portal cut along the scene seam: a graduated arcane rim throwing a
 * spray of gold shards, wrapped in an accretion band with satellites tracking it.
 */
export function paintTransitionLight(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  progress: number,
  direction: 1 | -1,
  deviceScale: number,
  animationTime = 0,
) {
  if (width <= 0 || height <= 0) return;
  const ratio = Math.min(deviceScale || 1, 1.25, Math.sqrt(2_000_000 / (width * height)));
  const canvas = context.canvas;
  const canvasWidth = Math.round(width * ratio);
  const canvasHeight = Math.round(height * ratio);
  if (canvas.width !== canvasWidth || canvas.height !== canvasHeight) {
    canvas.width = canvasWidth;
    canvas.height = canvasHeight;
  }
  context.clearRect(0, 0, canvas.width, canvas.height);
  const opacity = getTransitionLightOpacity(progress);
  if (opacity === 0) return;
  const motion = getSceneTransition(progress, direction);
  const compact = width < 700;
  const size = compact ? 0.66 : 1;
  const span = Math.hypot(width, height);
  const time = animationTime;
  // Everything streams the way the seam travels, so the portal reads as one
  // rotating ring rather than two unrelated halves.
  const flow = direction;

  context.save();
  context.scale(ratio, ratio);
  context.translate(width * (0.5 + motion.outgoingX), height * (0.5 + motion.outgoingY));
  context.rotate(motion.outgoingRotation * Math.PI / 180);
  context.scale(motion.outgoingScale, motion.outgoingScale);
  context.translate(-width / 2, -height / 2);
  context.globalCompositeOperation = "lighter";
  context.lineCap = "round";
  context.lineJoin = "round";

  const OVER = 0.09;
  const SPAN = 1 + OVER * 2;
  const basis = (u: number) => {
    const position = -OVER + u * SPAN;
    const point = getLightStreamPoint(progress, direction, position, 0, 0);
    const next = getLightStreamPoint(progress, direction, position + 0.004, 0, 0);
    const dx = (next.x - point.x) * width;
    const dy = (next.y - point.y) * height;
    const magnitude = Math.hypot(dx, dy) || 1;
    return { x: point.x * width, y: point.y * height, tx: dx / magnitude, ty: dy / magnitude };
  };
  /** The rim tapers to a point at each end instead of stopping at the frame edge. */
  const taper = (u: number) => {
    const edge = Math.min(u, 1 - u) / 0.2;
    return edge <= 0 ? 0 : Math.pow(fade(Math.min(1, edge)), 0.65);
  };
  const wander = (u: number, scale: number, drift: number) =>
    (fbm(u * scale + time * drift, time * 0.45 + scale) - 0.5) * 2;
  /** Rim centre-line, shared by every layer so they stay welded together. */
  const rim = (u: number) => {
    const point = basis(u);
    const offset = wander(u, 4.5, 0.5) * 9 * size * taper(u);
    return { x: point.x - point.ty * offset, y: point.y + point.tx * offset, tx: point.tx, ty: point.ty };
  };

  const stroke = (
    ax: number, ay: number, bx: number, by: number,
    lineWidth: number, color: string, alpha: number,
  ) => {
    if (alpha <= 0.004 || lineWidth <= 0.05) return;
    context.lineWidth = lineWidth;
    context.strokeStyle = `rgba(${color}, ${Math.min(1, alpha) * opacity})`;
    context.beginPath();
    context.moveTo(ax, ay);
    context.lineTo(bx, by);
    context.stroke();
  };
  const dot = (x: number, y: number, radius: number, color: string, alpha: number) => {
    if (alpha <= 0.004) return;
    context.globalAlpha = Math.min(1, alpha) * opacity;
    context.fillStyle = `rgba(${color}, 1)`;
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.fill();
    context.globalAlpha = 1;
  };

  // 1. Halo — the warm bloom the portal casts into both scenes.
  const haloSteps = compact ? 34 : 56;
  const halo = context.createRadialGradient(0, 0, 0, 0, 0, 1);
  halo.addColorStop(0, `rgba(${AMBER}, 0.5)`);
  halo.addColorStop(0.42, `rgba(${DEEP}, 0.16)`);
  halo.addColorStop(1, "rgba(120, 38, 0, 0)");
  const cell = span / haloSteps * 1.9;
  for (let index = 0; index <= haloSteps; index += 1) {
    const u = index / haloSteps;
    const envelope = taper(u);
    if (envelope <= 0) continue;
    const point = rim(u);
    const breathe = 0.6 + fbm(u * 2.6, time * 0.5) * 0.9;
    context.save();
    context.translate(point.x, point.y);
    context.rotate(Math.atan2(point.ty, point.tx));
    context.scale(cell, (30 + breathe * 52) * size * envelope);
    context.globalAlpha = opacity * 0.42 * envelope;
    context.fillStyle = halo;
    context.beginPath();
    context.arc(0, 0, 1, 0, Math.PI * 2);
    context.fill();
    context.restore();
  }
  context.globalAlpha = 1;

  // 2. Accretion band — sheared streaks orbiting the rim, drawn along the seam so
  // they read as matter in orbit rather than loose dashes.
  for (const streak of STREAKS) {
    const head = (streak.anchor + time * streak.travel * flow + 2) % 1;
    const envelope = taper(head);
    if (envelope <= 0.03) continue;
    const pulse = 0.45 + Math.sin(streak.fadePhase + time * 1.6) * 0.55;
    const drift = 9 + Math.abs(streak.offset) * 26;
    let previous: { x: number; y: number } | null = null;
    for (let step = 0; step <= 4; step += 1) {
      const u = head - streak.span * (step / 4) * flow;
      if (u < 0 || u > 1) { previous = null; continue; }
      const point = rim(u);
      const push = streak.offset * drift * size * taper(u);
      const x = point.x - point.ty * push;
      const y = point.y + point.tx * push;
      if (previous) {
        const trail = 1 - step / 4;
        stroke(previous.x, previous.y, x, y, streak.width * 3.4 * size, AMBER, 0.07 * trail * pulse * envelope);
        stroke(previous.x, previous.y, x, y, streak.width * size, GOLD, 0.3 * trail * pulse * envelope);
      }
      previous = { x, y };
    }
  }

  // 3. Mandala — two graduated rails riding either side of the rim with tick marks
  // struck between them. This is the arcane-circle read, drawn as orbital
  // graduations so it belongs to the rest of the page.
  const railSteps = compact ? 76 : 132;
  const railGap = 13 * size;
  for (const [ring, side] of [[0, -1], [0, 1], [1, -1], [1, 1]] as const) {
    let previous: { x: number; y: number } | null = null;
    for (let index = 0; index <= railSteps; index += 1) {
      const u = index / railSteps;
      const envelope = taper(u);
      const point = rim(u);
      const gap = railGap * (1 + ring * 1.5) * (1 + fbm(u * 3.1, time * 0.35) * 0.5);
      const x = point.x - point.ty * gap * side;
      const y = point.y + point.tx * gap * side;
      if (previous && envelope > 0) {
        // Segments wink in and out, so the rail looks inscribed rather than drawn.
        const glyph = fbm(u * 17 - time * flow * 1.5, side * 3.3 + ring * 9.1);
        const alpha = Math.max(0, glyph - 0.47) * 3.1 * (ring ? 0.45 : 1);
        stroke(previous.x, previous.y, x, y, 1.8 * size, GOLD, alpha * 1.3 * envelope);
        stroke(previous.x, previous.y, x, y, 5.5 * size, AMBER, alpha * 0.3 * envelope);
      }
      previous = { x, y };
    }
  }
  const tickCount = compact ? 34 : 58;
  for (let index = 0; index <= tickCount; index += 1) {
    const u = index / tickCount;
    const envelope = taper(u);
    if (envelope <= 0) continue;
    const beat = fbm(u * 9 - time * flow * 1.2, 7.7);
    if (beat < 0.4) continue;
    const point = rim(u);
    // Every fourth graduation is a long one, as on an instrument scale.
    const long = index % 4 === 0;
    const reach = (long ? 22 : 12) * size * (0.7 + beat * 0.6);
    const alpha = (beat - 0.4) * 1.7 * envelope;
    stroke(
      point.x - point.ty * reach, point.y + point.tx * reach,
      point.x + point.ty * reach, point.y - point.tx * reach,
      long ? 1.8 * size : 1.2 * size, GOLD, alpha * 0.95,
    );
  }

  // 4. Spark spray — the portal's signature. Shards stream along the rim, are
  // flung outward, and burn out as tapered gold slivers.
  const shardCount = compact ? 170 : SHARDS.length;
  for (let index = 0; index < shardCount; index += 1) {
    const shard = SHARDS[index];
    const life = (time * shard.speed + shard.anchor) % 1;
    const u = (shard.anchor + time * shard.travel * flow + 2) % 1;
    const envelope = taper(u);
    if (envelope <= 0.02) continue;
    // Sparks erupt in bursts travelling around the rim, not as an even hiss.
    const burst = fbm(u * 5.5 - time * flow * 0.9, shard.seed * 0.07);
    if (burst < 0.24) continue;
    const heat = Math.sin(life * Math.PI) ** 0.7 * envelope;
    if (heat <= 0.02) continue;
    const point = rim(u);
    const flare = shard.flare ? 2.6 : 1;
    // Outward, but swept hard along the rim's travel: the spray fans off the cut
    // rather than raining away from it.
    let dirX = -point.ty * shard.side * 0.75 + point.tx * flow * 1.15;
    let dirY = point.tx * shard.side * 0.75 + point.ty * flow * 1.15;
    const swirl = curl(point.x / 150 + shard.seed, point.y / 150 - time * 0.7);
    dirX += swirl.x * 0.35;
    dirY += swirl.y * 0.35;
    const magnitude = Math.hypot(dirX, dirY) || 1;
    dirX /= magnitude;
    dirY /= magnitude;
    const distance = life * life * shard.lift * flare * (compact ? 16 : 24) * size * envelope;
    const x = point.x + dirX * distance;
    const y = point.y + dirY * distance;
    // Sparks dim as they leave the rim, so none survive as loose debris.
    const glow = heat / (1 + distance / (52 * size));
    const tail = Math.min(30 * size * flare, shard.length * (5 + distance * 0.34) * size);
    const lineWidth = shard.width * 2.1 * size * (1 - life * 0.45) * flare;
    stroke(x, y, x - dirX * tail, y - dirY * tail, lineWidth * 3.4, AMBER, 0.16 * glow);
    stroke(x, y, x - dirX * tail, y - dirY * tail, lineWidth, GOLD, 0.95 * glow);
    dot(x, y, lineWidth * 1.15, WHITE, 0.95 * glow);
  }

  // 5. Rim — the incandescent cut itself, layered from ember out to a white core.
  const rimSteps = compact ? 96 : 160;
  const line: { x: number; y: number; envelope: number; grain: number }[] = [];
  for (let index = 0; index <= rimSteps; index += 1) {
    const u = index / rimSteps;
    const point = rim(u);
    const envelope = taper(u);
    const jitter = wander(u, 24, 1.7) * 2.2 * size * envelope;
    line.push({
      x: point.x - point.ty * jitter,
      y: point.y + point.tx * jitter,
      envelope,
      grain: 0.6 + fbm(u * 13 + time * 1.3, time * 0.6) * 0.95,
    });
  }
  const layers: [string, number, number][] = [
    [DEEP, 17, 0.13],
    [AMBER, 7, 0.24],
    [GOLD, 2.8, 0.44],
    [WHITE, 1.4, 0.92],
  ];
  for (const [color, scale, alpha] of layers) {
    for (let index = 0; index < line.length - 1; index += 1) {
      const a = line[index];
      const b = line[index + 1];
      const envelope = (a.envelope + b.envelope) / 2;
      if (envelope <= 0) continue;
      const grain = (a.grain + b.grain) / 2;
      const swell = scale > 2 ? grain : 0.85 + grain * 0.2;
      stroke(a.x, a.y, b.x, b.y, scale * size * envelope * swell, color, alpha * envelope);
    }
  }

  // 6. Satellites — bright bodies tracking the rim, each trailing its orbit and
  // throwing the four-point glint the hero footage has.
  for (const satellite of SATELLITES) {
    const head = (satellite.anchor + time * satellite.travel * flow + 2) % 1;
    const envelope = taper(head);
    if (envelope <= 0.08) continue;
    const drift = satellite.offset * 20 * size;
    const at = (u: number) => {
      const point = rim(u);
      const push = drift * taper(u);
      return { x: point.x - point.ty * push, y: point.y + point.tx * push };
    };
    let previous = at(head);
    for (let step = 1; step <= 6; step += 1) {
      const u = head - 0.02 * step * flow;
      if (u < 0 || u > 1) break;
      const next = at(u);
      const trail = 1 - step / 6;
      stroke(previous.x, previous.y, next.x, next.y, 1.4 * size * trail, GOLD, 0.4 * trail * envelope);
      previous = next;
    }
    const body = at(head);
    const twinkle = 0.65 + Math.sin(time * 3.1 + satellite.anchor * 10) * 0.35;
    const reach = satellite.glint * 15 * size * twinkle;
    stroke(body.x - reach, body.y, body.x + reach, body.y, 1, GOLD, 0.5 * envelope);
    stroke(body.x, body.y - reach, body.x, body.y + reach, 1, GOLD, 0.5 * envelope);
    dot(body.x, body.y, 5.5 * size, AMBER, 0.22 * envelope);
    dot(body.x, body.y, 1.9 * size, WHITE, 0.95 * envelope);
  }

  context.globalAlpha = 1;
  context.restore();
}
