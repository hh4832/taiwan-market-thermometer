import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { parseVerifiedHitReference, enrichLegacyHealth, HIT_SHA256 } from "../app/market-health-hit.mjs";

const fixture = JSON.parse(await readFile(new URL("./fixtures/market-health-hit-20261214.json", import.meta.url), "utf8"));
const raw = await readFile(new URL("../data/reference/phase_e_health_hit_reference.csv", import.meta.url), "utf8");
test("verified legacy replay matches actual 12/14 ALL and HIT counts without mutating original", async () => {
  const refs = await parseVerifiedHitReference(raw);
  assert.equal(refs.size, 59);
  const original = structuredClone(fixture.health);
  const h = enrichLegacyHealth(fixture.health, refs, fixture.provenance.data_date);
  assert.equal(h.hit_reference_status, "AVAILABLE");
  assert.equal(h.hit_reference_sha256, HIT_SHA256);
  assert.equal(h.hit_projection_source, "LEGACY_READ_ONLY_REPLAY");
  assert.deepEqual(fixture.health, original);
  for (const row of h.market_features)
    assert.deepEqual(fixture.expected_count_keys.map(k => row[k]), fixture.expected_counts[row.feature]);
  for (let i = 0; i < h.current_signals.length; i++) {
    const old = original.current_signals[i], now = h.current_signals[i];
    for (const key of Object.keys(old)) if (key !== "features") assert.deepEqual(now[key], old[key]);
    for (let j = 0; j < old.features.length; j++) {
      for (const key of Object.keys(old.features[j])) assert.deepEqual(now.features[j][key], old.features[j][key]);
    }
  }
  const row = h.current_signals.find(x => x.signal_date === "2026-12-14" && x.signal_id === "breadth_big_up_ratio_5d_pr126_60_80_c3").features[0];
  assert.equal(row.hit_reference_n, 291);
  assert.equal(row.hit_reference_min, -.08374385);
  assert.equal(row.hit_outside_range, true);
  assert.equal(row.outside_range, false);
  assert.equal(enrichLegacyHealth(h, refs, fixture.provenance.data_date), h);
});
test("missing or corrupt reference never invents HIT support", async () => {
  await assert.rejects(parseVerifiedHitReference(raw + "x"), /checksum/);
  const h = enrichLegacyHealth(fixture.health, null, fixture.provenance.data_date);
  assert.equal(h.hit_reference_status, "UNKNOWN");
  for (const row of h.market_features) {
    assert.equal(row.formal_hit_unknown, 5);
    assert.equal(row.research_hit_unknown, 4);
    assert.equal(row.formal_hit_outside, 0);
    assert.equal(row.research_hit_outside, 0);
  }
  assert.equal(enrichLegacyHealth(fixture.health, null, "2026-12-15"), fixture.health);
});
