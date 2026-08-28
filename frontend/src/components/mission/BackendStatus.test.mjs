import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";
import { runInNewContext } from "node:vm";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

const require = createRequire(import.meta.url);
const source = readFileSync(new URL("./BackendStatus.tsx", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

// Render the actual component with controlled query results, without a browser
// or a new test framework. Each render gets its own module and query state.
function renderBadge(query) {
  const exports = {};
  runInNewContext(compiled, {
    exports,
    require(id) {
      if (id === "@tanstack/react-query") return { useQuery: () => query };
      if (id === "@/lib/api/client") return { fetchSatellites: () => { throw new Error("Unexpected fetch in render test"); } };
      return require(id);
    },
  });
  return renderToStaticMarkup(exports.default());
}

for (const satellites of [["ISS (ZARYA)"], ["ISS (ZARYA)", "SDGSAT-1"], ["A", "B", "C"]]) {
  test(`backend health controls the badge for a roster of ${satellites.length}`, () => {
    const healthy = renderBadge({ data: { satellites, degraded: false } });
    assert.match(healthy, /Engine connected/);
    assert.match(healthy, /backend-status-ok/);
    const degraded = renderBadge({ data: { satellites, degraded: true } });
    assert.match(degraded, /Degraded TLE data/);
    assert.match(degraded, /backend-status-warn/);
  });
}

test("missing health is unknown rather than healthy", () => {
  for (const data of [undefined, { satellites: ["ISS (ZARYA)", "SDGSAT-1"] }]) {
    assert.match(renderBadge({ data }), /TLE status unavailable/);
  }
});

test("loading and failed refreshes take precedence over cached health", () => {
  assert.match(renderBadge({ isLoading: true }), /Connecting/);
  assert.match(renderBadge({ isError: true, data: { satellites: [], degraded: false } }), /Offline/);
});
