import assert from "node:assert/strict";
import test from "node:test";
import { getSceneTransition, getSceneEdge, getLightStreamPoint, getTransitionLightOpacity } from "./sceneTransition.ts";

const edgePoints = (motion) => [...motion.clipPath.matchAll(/([\d.]+)% ([\d.]+)%/g)]
  .slice(2).map((match) => [Number(match[1]), Number(match[2])]);

test("the outgoing scene starts fully visible and ends fully clipped", () => {
  for (const direction of [-1, 1]) {
    assert.ok(edgePoints(getSceneTransition(0, direction)).every(([, y]) => y === 100));
    assert.ok(edgePoints(getSceneTransition(1, direction)).every(([, y]) => y === 0));
    assert.equal(getSceneTransition(0, direction).outgoingScale, 1);
    const end = getSceneTransition(1, direction);
    assert.equal(end.incomingScale, 1);
    assert.ok(end.incomingX === 0 && end.incomingY === 0 && end.incomingRotation === 0);
  }
});

test("successive boundaries mirror the diagonal and liquid curve", () => {
  for (const progress of [0.1, 0.25, 0.5, 0.75, 0.9]) {
    const right = getSceneTransition(progress, 1);
    const left = getSceneTransition(progress, -1);
    assert.equal(right.outgoingX, -left.outgoingX);
    assert.equal(right.incomingRotation, -left.incomingRotation);
    assert.deepEqual(edgePoints(right).map(([, y]) => y), edgePoints(left).map(([, y]) => y).reverse());
  }
});

test("the fluid edge advances continuously and remains bounded", () => {
  for (const direction of [-1, 1]) {
    let previous = edgePoints(getSceneTransition(0, direction));
    for (let step = 1; step <= 100; step += 1) {
      const edge = edgePoints(getSceneTransition(step / 100, direction));
      edge.forEach(([x, y], index) => {
        assert.ok(x >= 0 && x <= 100 && y >= 0 && y <= 100);
        assert.ok(y <= previous[index][1] + 0.001);
        assert.ok(previous[index][1] - y < 4);
      });
      previous = edge;
    }
  }
});

test("reverse scrolling is deterministic and overscroll clamps to the endpoints", () => {
  const forward = Array.from({ length: 21 }, (_, step) => getSceneTransition(step / 20, 1));
  for (let step = 20; step >= 0; step -= 1) {
    assert.deepEqual(getSceneTransition(step / 20, 1), forward[step]);
  }
  assert.deepEqual(getSceneTransition(-1, 1), getSceneTransition(0, 1));
  assert.deepEqual(getSceneTransition(2, 1), getSceneTransition(1, 1));
});

test("the gold core follows the exact reveal edge and mirrors between sections", () => {
  for (const progress of [0.15, 0.35, 0.5, 0.7, 0.85]) {
    for (const position of [0, 0.2, 0.5, 0.8, 1]) {
      const core = getLightStreamPoint(progress, 1, position, 0, 0);
      assert.equal(core.y, getSceneEdge(progress, position, 1));
      const right = getLightStreamPoint(progress, 1, position, 0.1, 2);
      const left = getLightStreamPoint(progress, -1, position, 0.1, 2);
      assert.ok(Math.abs(right.x + left.x - 1) < 1e-10);
      assert.ok(Math.abs(right.y - left.y) < 1e-10);
    }
  }
});

test("light trails clear at the endpoints and retrace on reverse scroll", () => {
  for (const progress of [-0.2, 0, 1, 1.2]) assert.equal(getTransitionLightOpacity(progress), 0);
  assert.equal(getTransitionLightOpacity(0.5), 1);
  const points = Array.from({ length: 101 }, (_, index) => getLightStreamPoint(index / 100, 1, 0.42, 0.14, 2));
  for (let index = 100; index >= 0; index -= 1) {
    assert.deepEqual(getLightStreamPoint(index / 100, 1, 0.42, 0.14, 2), points[index]);
    assert.ok(Number.isFinite(points[index].x) && Number.isFinite(points[index].y));
    if (index > 0) assert.ok(Math.abs(points[index].y - points[index - 1].y) < 0.05);
  }
});
