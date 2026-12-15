// Transitional projection for older published schema-1 snapshots only.
// The Python daily publisher remains the canonical source. No vote changes.
export const ALL_SHA = "fb97c27d865dbeebec18f9442de70fb6aaa60f4217bd846ced0ca2c4d56df00b";
export const LEGACY_ALL_SHA = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646";
export const HIT_SHA = "db3a456dfd3b5167286c2444dafdf19091ec62a6b8dd5057bc814a36c263ae83";
export const LEGACY_HIT_SHA = "119ab712fb120ac6f2f8d54176db78ea5c48e4e6c04a55f882913a2d2b5743cc";
export const VERSION = "PHASE_E_EVIDENCE_HIT_V2";
const FEATURES = ["return20","return5","bias20","rv20","er20","up_ratio"];
const NOTE = "HIT 為各研究類型成功案例的描述性子集（ABS_HIT／REL_HIT／COND_HIT），非正式勝率、非因果效果、非校準告警；落在 HIT 範圍內不代表較高命中機率。";
const TYPES = {absolute:"ABS_HIT",relative:"REL_HIT",conditional:"COND_HIT"};
const CONDITIONAL_IDS = new Set(["margin_sell_prior5_c3","margin_sell_prior5_c5","margin_buy_prior5_c5","margin_buy_prior5_c10","margin_buy_prior5_c20","margin_sell_prior5_k5_c10","margin_sell_prior5_k5_c20","short_repayment_prior5_c5","short_repayment_prior5_c10","short_cover_prior5_c5","short_cover_prior5_c10","short_cover_prior5_k3_c20","short_repayment_prior5_k10_w126_c20","short_sell_prior5_c5"]);
export function parseReferences(allText, hitText, expectedCount=67) {
  const read = (raw) => {
    const [header,...lines] = raw.trimEnd().split("\n");
    if(header!=="signal_id,"+FEATURES.join(",") || lines.length!==expectedCount)throw Error("invalid reference shape");
    const result=new Map();
    for(const line of lines){
      const [sid,...fields]=line.split(",");
      if(!sid||result.has(sid)||fields.length!==6)throw Error("invalid reference ID");
      result.set(sid,Object.fromEntries(FEATURES.map((f,i)=>[f,fields[i].split(":").map(x=>{if(x==="")return null;if(!/^-?\d+$/.test(x)||!Number.isSafeInteger(Number(x)))throw Error("invalid reference number");return Number(x);})])));
    }
    return result;
  };
  const all=read(allText),hit=read(hitText),refs=new Map();
  for(const [sid,features] of all){
    if(!hit.has(sid))throw Error("reference ID mismatch");
    const entries={};
    for(const f of FEATURES){
      const a=features[f],h=hit.get(sid)[f];
      if(a.length!==4||h.length!==8||a.some(x=>x==null))throw Error("invalid reference columns");
      const [alo,ahi,al,ah]=a,[an,en,un,hn,lo,hi,nl,nh]=h;
      if([an,en,un].some(x=>x==null||x<0)||en+un!==an||alo>ahi||al<0||ah<0)throw Error("invalid sample accounting");
      if(hn==null){if(en!==0||[lo,hi,nl,nh].some(x=>x!=null))throw Error("undefined HIT reference");}
      else if(hn<0||hn>en||nl==null||nh==null||nl<0||nh<0||nl>Math.min(hn,al)||nh>Math.min(hn,ah)|| (hn===0?(lo!=null||hi!=null):(lo==null||hi==null||lo<alo||hi>ahi||lo>hi)))throw Error("invalid HIT bounds/counts");
      entries[f]={alo:alo/1e8,ahi:ahi/1e8,all_reference_n:an,hit_evaluable_n:en,hit_unknown_n:un,hit_reference_n:hn,hit_reference_min:lo==null?null:lo/1e8,hit_reference_max:hi==null?null:hi/1e8,hit_tail_low:nl,hit_tail_high:nh,all_tail_low:al,all_tail_high:ah};
    }
    refs.set(sid,entries);
  }
  return refs;
}
export async function verifyReferences(allText,hitText){
  const sha=async s=>Array.from(new Uint8Array(await globalThis.crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))),b=>b.toString(16).padStart(2,"0")).join("");
  const a=await sha(allText),h=await sha(hitText);
  if(a===ALL_SHA&&h===HIT_SHA)return parseReferences(allText,hitText,67);
  if(a===LEGACY_ALL_SHA&&h===LEGACY_HIT_SHA)return parseReferences(allText,hitText,59);
  throw Error("reference checksum mismatch");
}
const empty=Object.fromEntries(["all_reference_n","hit_evaluable_n","hit_unknown_n","hit_reference_n","hit_reference_min","hit_reference_max","hit_tail_low","hit_tail_high","all_tail_low","all_tail_high"].map(k=>[k,null]));
export function enrichLegacyHealth(health,refs){
  const legacy=refs?.size===59;
  const available=Boolean((legacy||refs?.size===67)&&health.reference_status==="AVAILABLE"&&health.reference_sha256===(legacy?LEGACY_ALL_SHA:ALL_SHA));
  const enrichEvent=r=>{
    const kind=CONDITIONAL_IDS.has(r.signal_id)?"COND_HIT":TYPES[r.evidence_scope]||"UNKNOWN";
    const features=r.features.map(f=>{
      const ref=available&&kind!=="UNKNOWN"&&r.coverage!=="NO_EXACT_REFERENCE"?refs.get(r.signal_id)?.[f.feature]:undefined;
      let fields=empty;
      if(ref&&f.reference_min===ref.alo&&f.reference_max===ref.ahi){const {alo,ahi,...v}=ref;fields=v;}
      const lo=fields.hit_reference_min,hi=fields.hit_reference_max,val=f.value;
      return {...f,...fields,hit_outside_range:lo!=null&&hi!=null&&typeof val==="number"&&Number.isFinite(val)?val<lo||val>hi:null,hit_tail_nonoverlap:f.fixed_band==="P0-1"?fields.hit_tail_low:f.fixed_band==="P99-100"?fields.hit_tail_high:null};
    });
    const flags=features.map(f=>f.hit_outside_range);
    return {...r,features,hit_evidence_type:kind,hit_status:flags.includes(true)?"CAUTION":!flags.length||flags.includes(null)?"UNKNOWN":"NO_RANGE_ALERT",hit_coverage:!flags.length||flags.every(x=>x==null)?"UNKNOWN":flags.includes(null)?"PARTIAL":"COMPLETE"};
  };
  const current_signals=health.current_signals.map(enrichEvent),retrospective=health.retrospective.map(enrichEvent);
  const market_features=health.market_features.map(m=>{
    const fields={};
    for(const [name,eligible] of [["formal",true],["research",false]]){
      const flags=current_signals.filter(r=>r.formal_vote_eligible===eligible).map(r=>r.features.find(f=>f.feature===m.feature)?.hit_outside_range??null);
      fields[name+"_hit_outside"]=flags.filter(x=>x===true).length;
      fields[name+"_hit_unknown"]=flags.filter(x=>x==null).length;
    }
    return {...m,...fields};
  });
  return {...health,current_signals,retrospective,market_features,hit_reference_version:legacy?"PHASE_E_EVIDENCE_HIT_V1":VERSION,hit_reference_status:available?"AVAILABLE":"UNKNOWN",hit_reference_sha256:available?(legacy?LEGACY_HIT_SHA:HIT_SHA):null,notes:[...new Set([...(health.notes||[]),NOTE])]};
}
