import assert from "node:assert/strict";
import test from "node:test";
import {build} from "esbuild";
import {readFile, rm} from "node:fs/promises";
import {join} from "node:path";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {verifyReferences, enrichLegacyHealth} from "../app/api/market-data/market-health-hit.mjs";

const fixture = JSON.parse(await readFile(new URL("./fixtures/market-health-hit-2026-12-14.json", import.meta.url), "utf8"));
const all = await readFile(new URL("../data/reference/phase_e_health_reference_59.csv", import.meta.url), "utf8");
const hit = await readFile(new URL("../data/reference/phase_e_health_hit_reference_59.csv", import.meta.url), "utf8");

test("every clickable ALL/HIT count renders the same number of trigger-day signal details", async () => {
  const outfile = join(process.cwd(), ".sites-runtime", `market-health-${process.pid}.mjs`);
  await build({entryPoints:[new URL("../app/market-health.tsx", import.meta.url).pathname], outfile,
    bundle:true, platform:"node", format:"esm", packages:"external", jsx:"automatic"});
  try {
    const {MarketHealthMonitor} = await import(`${new URL(`file://${outfile}`).href}?${Date.now()}`);
    const health = enrichLegacyHealth({...fixture.health, retrospective:fixture.health.retrospective||[],
      modules:fixture.health.modules||[], performance:fixture.health.performance||[], notes:fixture.health.notes||[],
      retrospective_since:fixture.health.retrospective_since||"2026-09-01"}, await verifyReferences(all, hit));
    const html = renderToStaticMarkup(React.createElement(MarketHealthMonitor,
      {health, asOf:fixture.health.as_of_date}));
    assert.doesNotMatch(html, /數字與明細不一致/);
    assert.match(html, /ABS_HIT/);
    assert.match(html, /REL_HIT/);
    for (const row of health.market_features) {
      for (const [label, formal, research] of [
        ["ALL 範圍外", row.formal_outside, row.research_outside],
        ["ALL 未能比較", row.formal_unknown, row.research_unknown],
        ["HIT 範圍外", row.formal_hit_outside, row.research_hit_outside],
        ["HIT 未能比較", row.formal_hit_unknown, row.research_hit_unknown],
        ["觸發日市場極端", row.formal_extreme, row.research_extreme],
      ]) {
        assert.match(html, new RegExp(`${label}[\\s\\S]*?<summary>正式 ${formal}<\\/summary>`));
        assert.match(html, new RegExp(`${label}[\\s\\S]*?<summary>研究 ${research}<\\/summary>`));
      }
    }
    const event = health.current_signals.find(r => r.signal_date === "2026-12-10" && r.signal_id === "breadth_big_up_ratio_5d_pr126_60_80_c3");
    assert(event);
    assert.match(html, new RegExp(`${event.signal_date} → ${event.target_date}`));
    assert.match(html, /觸發日數值 <b>-9\.7573%<\/b>/);
    assert.match(html, /HIT \(ABS_HIT\)/);
  } finally {
    await rm(outfile, {force:true});
  }
});
