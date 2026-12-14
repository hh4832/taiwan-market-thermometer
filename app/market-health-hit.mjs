/**
 * Legacy projection compatibility only. Normal new runs use Python's
 * dashboard.market_health_hit. The frozen, checksummed CSV is shared.
 * Never alter forecasts, votes, ALL fields, outcomes or the raw publication.
 */
export const HIT_SHA256 = "ef2b340ed0a98186bff629608d0529c0462518e59fcc94bb914b5cb5d05826d8";
export const ALL_SHA256 = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646";
export const FEATURES = ["return20", "return5", "bias20", "rv20", "er20", "up_ratio"];
const NOTE = "HIT 只採固定參考期間原始方向命中事件；relative／conditional 無方向 HIT 定義，標為 UNKNOWN。HIT 範圍較窄受樣本數影響，並非失敗機率、有效性檢定或正式停用門檻。";
const finite = v => typeof v === "number" && Number.isFinite(v);

export async function parseVerifiedHitReference(raw) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(raw));
  const sha = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
  if (sha !== HIT_SHA256) throw new Error("Phase E HIT reference checksum mismatch");
  const lines = raw.trimEnd().split("\n");
  if (lines.length !== 60 || lines[0] !== ["signal_id", ...FEATURES].join(",")) throw new Error("invalid HIT reference schema");
  const refs = new Map();
  for (const line of lines.slice(1)) {
    const [id, ...values] = line.split(",");
    if (!id || values.length !== 6 || refs.has(id)) throw new Error("invalid HIT reference ID");
    const row = new Map();
    for (let i = 0; i < 6; i++) {
      const parts = values[i].split(":");
      if (parts.length !== 6 || parts.some(x => x !== "" && !/^-?\d+$/.test(x))) throw new Error("invalid HIT field");
      const [n, hn, lo, hi, nl, nh] = parts.map(x => x === "" ? null : Number(x));
      if (n === null || n < 0 || (hn === null ? [lo, hi, nl, nh].some(x => x !== null) :
          !(hn >= 0 && hn <= n && nl !== null && nh !== null && nl >= 0 && nl <= hn && nh >= 0 && nh <= hn &&
            (hn === 0 ? lo === null && hi === null : lo !== null && hi !== null && lo <= hi)))) throw new Error("invalid HIT support");
      row.set(FEATURES[i], [n, hn, lo === null ? null : lo / 1e8, hi === null ? null : hi / 1e8, nl, nh]);
    }
    refs.set(id, row);
  }
  return refs;
}

export function enrichLegacyHealth(health, refs, asOf) {
  if (!health || health.mode !== "READ_ONLY_SHADOW" || health.schema_version !== 1 ||
      health.as_of_date !== asOf || Object.hasOwn(health, "hit_reference_status") ||
      !Array.isArray(health.market_features) || !Array.isArray(health.current_signals) ||
      !Array.isArray(health.retrospective)) return health;
  const out = structuredClone(health);
  const available = refs instanceof Map && refs.size === 59 &&
      out.reference_status === "AVAILABLE" && out.reference_sha256 === ALL_SHA256;
  out.hit_reference_status = available ? "AVAILABLE" : "UNKNOWN";
  out.hit_reference_sha256 = available ? HIT_SHA256 : null;
  out.hit_projection_source = "LEGACY_READ_ONLY_REPLAY";
  out.notes = [...(Array.isArray(out.notes) ? out.notes : []), NOTE,
    "HIT 舊版 payload 唯讀重算：使用原觸發日已發布特徵，不重新產生訊號或改寫正式投票。"];
  for (const event of [...out.retrospective, ...out.current_signals]) {
    const rows = Array.isArray(event.features) ? event.features : [];
    for (const f of rows) {
      Object.assign(f, {
        reference_n: null, hit_reference_min: null, hit_reference_max: null, hit_reference_n: null,
        hit_tail_low: null, hit_tail_high: null, hit_tail_nonoverlap: null, hit_outside_range: null,
        hit_reference_reason: available ? "NO_EXACT_REFERENCE" : "REFERENCE_UNAVAILABLE",
      });
      const ref = available ? refs.get(event.signal_id)?.get(f.feature) : undefined;
      if (!ref || event.coverage === "NO_EXACT_REFERENCE" || !finite(f.reference_min) || !finite(f.reference_max)) continue;
      const [n, hn, lo, hi, nl, nh] = ref;
      f.reference_n = n;
      if (event.evidence_scope !== "absolute" || hn === null) {
        f.hit_reference_reason = "HIT_NOT_DEFINED";
        continue;
      }
      if (hn === 0) {
        Object.assign(f, {hit_reference_n: 0, hit_tail_low: nl, hit_tail_high: nh, hit_reference_reason: "NO_HIT_SAMPLES"});
        continue;
      }
      if (!(f.reference_min <= lo && lo <= hi && hi <= f.reference_max)) {
        f.hit_reference_reason = "REFERENCE_MISMATCH";
        continue;
      }
      Object.assign(f, {
        hit_reference_min: lo, hit_reference_max: hi, hit_reference_n: hn,
        hit_tail_low: nl, hit_tail_high: nh,
        hit_tail_nonoverlap: f.fixed_band === "P0-1" ? nl : f.fixed_band === "P99-100" ? nh : null,
        hit_reference_reason: finite(f.value) ? "AVAILABLE" : "MISSING_VALUE",
        hit_outside_range: finite(f.value) ? f.value < lo || f.value > hi : null,
      });
    }
    const flags = rows.map(f => f.hit_outside_range);
    event.hit_status = flags.includes(true) ? "OUTSIDE" : flags.length !== 6 || flags.some(v => v == null) ? "UNKNOWN" : "IN_RANGE";
  }
  for (const row of out.market_features) {
    for (const [name, formal] of [["formal", true], ["research", false]]) {
      const matches = out.current_signals.filter(e => e.formal_vote_eligible === formal)
        .map(e => e.features?.find(f => f.feature === row.feature));
      row[name + "_hit_outside"] = matches.filter(f => f?.hit_outside_range === true).length;
      row[name + "_hit_unknown"] = matches.filter(f => f?.hit_outside_range == null).length;
    }
  }
  return out;
}
