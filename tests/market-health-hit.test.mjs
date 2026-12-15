import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {verifyReferences,enrichLegacyHealth} from "../app/api/market-data/market-health-hit.mjs";
import {webcrypto} from "node:crypto";
if(!globalThis.crypto)Object.defineProperty(globalThis,"crypto",{value:webcrypto});
const all=readFileSync(new URL("../data/reference/phase_e_health_reference.csv",import.meta.url),"utf8");
const hit=readFileSync(new URL("../data/reference/phase_e_health_hit_reference.csv",import.meta.url),"utf8");
const fixture=JSON.parse(readFileSync(new URL("./fixtures/market-health-hit-2026-12-14.json",import.meta.url),"utf8"));
test("verified frozen references and exact latest counts",async()=>{
 const refs=await verifyReferences(all,hit);assert.equal(refs.size,59);
 const h=enrichLegacyHealth(fixture.health,refs);
 assert.equal(h.hit_reference_status,"AVAILABLE");
 assert.deepEqual(h.market_features.map(f=>[f.formal_hit_outside,f.research_hit_outside,f.formal_hit_unknown,f.research_hit_unknown]),fixture.expected);
 assert.deepEqual(h.market_features.map(f=>[f.formal_outside,f.research_outside,f.formal_unknown,f.research_unknown]),[
  [0,0,0,1],[0,1,0,1],[0,1,0,1],[5,2,0,1],[0,0,0,1],[0,0,0,1]
 ]);
 for(let i=0;i<h.current_signals.length;i++){
  const old=fixture.health.current_signals[i],next=h.current_signals[i];
  for(const k of Object.keys(old))if(k!=="features")assert.deepEqual(next[k],old[k]);
  for(let j=0;j<old.features.length;j++){for(const k of Object.keys(old.features[j]))assert.deepEqual(next.features[j][k],old.features[j][k]);}
 }
 const missing=h.current_signals.find(r=>r.coverage==="NO_EXACT_REFERENCE");
 assert(missing.features.every(f=>f.hit_outside_range===null));
});
test("corruption fails closed without changing ALL",async()=>{
 await assert.rejects(()=>verifyReferences(all,hit+"\n"));
 const h=enrichLegacyHealth(fixture.health,new Map());
 assert.equal(h.hit_reference_status,"UNKNOWN");assert(h.current_signals.every(r=>r.features.every(f=>f.hit_outside_range===null)));
 assert.equal(h.market_features[3].formal_outside,5);
});
