"use client";

import { useState } from "react";

type Feature = { feature: string; label: string; value: number | null; fixed_band: string; extreme: boolean; reference_min?: number | null; reference_max?: number | null; outside_range?: boolean | null; tail_nonoverlap?: number | null; formal_outside?: number; research_outside?: number; formal_extreme?: number; research_extreme?: number; formal_unknown?: number; research_unknown?: number; reference_n?: number | null; hit_reference_min?: number | null; hit_reference_max?: number | null; hit_reference_n?: number | null; hit_tail_low?: number | null; hit_tail_high?: number | null; hit_tail_nonoverlap?: number | null; hit_outside_range?: boolean | null; hit_reference_reason?: string; formal_hit_outside?: number; research_hit_outside?: number; formal_hit_unknown?: number; research_hit_unknown?: number };
type Evidence = { signal_date: string; target_date: string | null; signal_id: string; source: string; module: string; horizon: number; direction: string; evidence_scope: string; research_status: string; event_origin: string; formal_vote_eligible: boolean; status: string; coverage: string; reasons: string; hit_status?: string; features: Feature[]; outcome: string; directional_return: number | null };
type ModuleHealth = { source: string; module: string; registry_variants: number; formal_variants: number; daily_variants: number; data_status: string; current_matched_variants: number; caution_variants: number; unknown_variants: number; production_ledger_count?: number; production_ledger_state?: string };
type Performance = { source: string; module: string; origin: string; complete_days: number; matured_count: number | null; hit_count: number | null; latest20_hit: number | null; latest20_directional_return: number | null; latest20_es10: number | null; status: string };
export type MarketHealth = { schema_version: number; mode: string; as_of_date: string; reference_period: string; reference_status: string; hit_reference_status?: string; hit_projection_source?: string; status: string; market_state: string; market_features: Feature[]; next_target_date: string | null; current_signals: Evidence[]; retrospective: Evidence[]; modules: ModuleHealth[]; performance: Performance[]; retrospective_since: string; notes: string[] };
const bands = ["P0-1", "P1-5", "P5-20", "P20-80", "P80-95", "P95-99", "P99-100"];
const widths = [1, 4, 15, 60, 15, 4, 1];
const pct = (n: number | null | undefined, digits = 2) => typeof n === "number" && Number.isFinite(n) ? `${(n * 100).toFixed(digits)}%` : "—";
const count = (n: number | null | undefined) => typeof n === "number" ? String(n) : "—";
const names: Record<string, string> = { EXTREME: "極端市場", NO_EXTREME_OBSERVED: "未見極端（非健康認證）", UNKNOWN: "UNKNOWN · 資料不足", CAUTION: "保守解讀", NO_RANGE_ALERT: "未見範圍警示", PARTIAL: "部分資料", COMPLETE: "六項可評估", NO_EXACT_REFERENCE: "無相同研究參考", OBSERVED_UNCALIBRATED: "已觀察／未校準", RESEARCH_ONLY: "研究用", OBSERVED: "已評估", NOT_ACTIVATED: "未啟用", AVAILABLE: "可評估", OBSERVED_FORMAL: "曾有正式預測", NO_FORMAL_IN_LEDGER: "ledger 尚無正式預測", NOT_FORMAL_ENABLED: "未啟用正式計票" };
const display = (s: string) => names[s] || s;
const tone = (s: string) => s === "CAUTION" || s === "EXTREME" ? "warning" : s === "UNKNOWN" || s === "PARTIAL" || s === "NO_EXACT_REFERENCE" || s === "NOT_ACTIVATED" ? "unknown" : "neutral";
function Status({ state }: { state: string }) { return <span className={`mh-chip ${tone(state)}`}>{display(state)}</span>; }
type WarningKind = "outside" | "hit_outside" | "extreme" | "unknown" | "hit_unknown";
const rangeState = (v: boolean | null | undefined) => v === true ? "範圍外" : v === false ? "範圍內" : "UNKNOWN";
const rangeTone = (v: boolean | null | undefined) => v === true ? "mh-outside" : v == null ? "mh-unknown" : "";
const numberOrUnknown = (n: number | null | undefined) => typeof n === "number" && Number.isFinite(n) ? String(n) : "UNKNOWN";
const valueOrUnknown = (n: number | null | undefined) => typeof n === "number" && Number.isFinite(n) ? pct(n, 4) : "UNKNOWN";
const reasonLabels: Record<string, string> = {
  HIT_NOT_DEFINED: "原研究未定義方向 HIT", NO_EXACT_REFERENCE: "無同變體／版本參考",
  REFERENCE_UNAVAILABLE: "固定參考不可用", NO_HIT_SAMPLES: "沒有有效 HIT 樣本",
  MISSING_VALUE: "觸發日特徵缺值", REFERENCE_MISMATCH: "參考範圍不一致",
};
const needsAttention = (r: Evidence) => r.status !== "NO_RANGE_ALERT" || r.coverage !== "COMPLETE" ||
  r.hit_status === "OUTSIDE" || r.hit_status === "UNKNOWN";
function ReferenceCell({ f, hit = false }: { f: Feature; hit?: boolean }) {
  const flag = hit ? f.hit_outside_range : f.outside_range;
  const lo = hit ? f.hit_reference_min : f.reference_min;
  const hi = hit ? f.hit_reference_max : f.reference_max;
  const n = hit ? f.hit_reference_n : f.reference_n;
  const tail = hit ? f.hit_tail_nonoverlap : f.tail_nonoverlap;
  return <div className="mh-ref-cell"><span className={rangeTone(flag)}>{rangeState(flag)}</span>
    <span>{valueOrUnknown(lo)} ～ {valueOrUnknown(hi)}</span>
    <small>N={numberOrUnknown(n)} · 當前尾端非重疊 {tail == null ? "—" : tail}</small>
    {hit && <small>低尾／高尾：{numberOrUnknown(f.hit_tail_low)}／{numberOrUnknown(f.hit_tail_high)}</small>}
    {hit && flag == null && <small>{reasonLabels[f.hit_reference_reason || ""] || "無可比較資料"}</small>}
  </div>;
}
function warningMatch(f: Feature | undefined, kind: WarningKind) {
  if (kind === "outside") return f?.outside_range === true;
  if (kind === "hit_outside") return f?.hit_outside_range === true;
  if (kind === "extreme") return f?.extreme === true;
  if (kind === "unknown") return f?.outside_range == null;
  return f?.hit_outside_range == null;
}
function ImpactDetails({ row, events, kind, label }: { row: Feature; events: Evidence[]; kind: WarningKind; label: string }) {
  const formal = row[`formal_${kind}`], research = row[`research_${kind}`];
  const known = typeof formal === "number" && typeof research === "number";
  const matches = known ? events.flatMap(event => {
    const f = event.features?.find(f => f.feature === row.feature);
    return warningMatch(f, kind) ? [{event, f}] : [];
  }) : [];
  const cls = kind === "outside" || kind === "hit_outside" ? (formal || research ? "mh-outside" : "") :
    kind === "extreme" ? (formal || research ? "mh-extreme" : "") : "mh-unknown";
  return <details className={`mh-impact mh-impact-details ${cls}`}>
    <summary aria-label={label + "：展開受影響訊號"}>
      {label}：正式 {numberOrUnknown(formal)}／研究 {numberOrUnknown(research)}
    </summary>
    {!known ? <p className="mh-note">UNKNOWN：此 payload 尚未提供對應計數。</p> : <>
      {matches.length !== formal + research && <p className="mh-note">計數與明細不一致，請保守解讀。</p>}
      {!matches.length && <p className="mh-note">沒有符合此分類的可見變體。</p>}
      {matches.map(({event, f}) => <article className="mh-impact-item" key={`${event.signal_date}/${event.signal_id}/${event.target_date}`}>
        <small>{event.formal_vote_eligible ? "正式資格" : "研究（不計票）"} · {event.signal_date} → {event.target_date || "UNKNOWN"}</small>
        <b>{event.signal_id}</b>
        {f ? <><p>觸發值：{valueOrUnknown(f.value)} · {f.fixed_band}</p>
          <div className="mh-impact-ref"><b>ALL</b><ReferenceCell f={f}/><b>HIT</b><ReferenceCell f={f} hit/></div>
        </> : <p>UNKNOWN：缺少觸發日特徵。</p>}
      </article>)}
    </>}
  </details>;
}
function FeatureCard({ row, events }: { row: Feature; events: Evidence[] }) {
  return <div className={`mh-feature ${row.extreme ? "mh-alert" : ""}`}>
    <span className="kicker">{row.label}</span><strong>{pct(row.value)}</strong>
    <div><Status state={row.fixed_band === "UNKNOWN" ? "UNKNOWN" : row.extreme ? "EXTREME" : row.fixed_band} />{row.extreme && <span className="mh-band-label">{row.fixed_band}</span>}</div>
    <div className="mh-percentile" aria-label={`固定歷史區間 ${row.fixed_band}`}>{bands.map((b, i) => <span key={b} title={b} className={`${i === 0 || i === 6 ? "tail" : "middle"} ${b === row.fixed_band ? "selected" : ""}`} style={{ flexGrow: widths[i] }} />)}</div>
    <small>固定參考分箱，非精確百分位 · 點擊數字查看明細</small>
    <ImpactDetails row={row} events={events} kind="outside" label="ALL 範圍外"/>
    <ImpactDetails row={row} events={events} kind="hit_outside" label="HIT 範圍外"/>
    <ImpactDetails row={row} events={events} kind="extreme" label="觸發日市場極端"/>
    <ImpactDetails row={row} events={events} kind="unknown" label="ALL 未能比較"/>
    <ImpactDetails row={row} events={events} kind="hit_unknown" label="HIT 未能比較"/>
  </div>;
}
function EvidenceTable({ rows }: { rows: Evidence[] }) {
  if (!rows.length) return <p className="mh-note">此篩選下沒有可列出的 ledger 事件；不代表資料完整或模型健康。</p>;
  return <div className="mh-evidence-list">{rows.map((r) =>
    <details className="history-card mh-evidence" key={`${r.signal_date}/${r.signal_id}/${r.target_date}`}>
      <summary><div><span className="kicker">{r.module} · {r.signal_date} → {r.target_date || "—"}</span><h3>{r.signal_id}</h3><small>{r.formal_vote_eligible ? "正式資格（變體，非淨票）" : `研究／${r.research_status}（不計票）`} · {r.evidence_scope} · {r.event_origin}</small></div>
      <div className="mh-summary-status"><Status state={r.status}/><Status state={r.coverage}/><span className={`mh-chip ${r.hit_status === "OUTSIDE" ? "mh-outside" : r.hit_status === "IN_RANGE" ? "" : "mh-unknown"}`}>HIT {r.hit_status === "OUTSIDE" ? "範圍外" : r.hit_status === "IN_RANGE" ? "範圍內" : "UNKNOWN"}</span></div></summary>
      <div className="mh-details"><p>{r.reasons}</p><p><b>正式結果：</b>{r.outcome} · {pct(r.directional_return, 3)}（方向報酬；研究訊號不生成方向結果）</p>
        <div className="mh-table-wrap"><table className="mh-table"><thead><tr><th>觸發日特徵</th><th>數值</th><th>市場極端／分箱</th><th>ALL 同變體參考</th><th>HIT 同變體參考</th></tr></thead><tbody>
          {r.features.map(f => <tr key={f.feature} className={f.outside_range || f.hit_outside_range || f.extreme ? "mh-alert" : ""}><td>{f.label}</td><td>{valueOrUnknown(f.value)}</td><td className={f.value == null || f.fixed_band === "UNKNOWN" ? "mh-unknown" : f.extreme ? "mh-extreme" : ""}>{f.fixed_band} · {f.value == null || f.fixed_band === "UNKNOWN" ? "未知" : f.extreme ? "極端" : "非極端"}</td><td><ReferenceCell f={f}/></td><td><ReferenceCell f={f} hit/></td></tr>)}
        </tbody></table></div>
      </div>
    </details>)}</div>;
}
export function MarketHealthMonitor({ health, asOf, compact = false, onOpen }: { health?: MarketHealth | null; asOf: string; compact?: boolean; onOpen?: () => void }) {
  const [module, setModule] = useState("ALL"), [month, setMonth] = useState("ALL"), [origin, setOrigin] = useState("ALL"), [alertOnly, setAlertOnly] = useState(true), [limit, setLimit] = useState(30);
  if (!health || health.schema_version !== 1 || health.as_of_date !== asOf || (health.status === "UNKNOWN" && !health.market_features?.length)) return <section className="mh-section"><div className="mh-heading"><div><span className="kicker">MARKET HEALTH MONITOR</span><h2>市場狀態與可信度</h2></div><Status state="UNKNOWN" /></div><p>此 run 尚未提供同日期的監控 artifact。不以舊資料、空白或零值推算；正式票不變。</p></section>;
  const affected = health.current_signals.filter(needsAttention);
  const months = [...new Set(health.retrospective.map(r => r.signal_date.slice(0, 7)))].sort().reverse();
  const filtered = health.retrospective.filter(r => (module === "ALL" || r.source === module) && (month === "ALL" || r.signal_date.startsWith(month)) && (origin === "ALL" || r.event_origin === origin) && (!alertOnly || needsAttention(r)));
  return <div className="mh-view"><section className="mh-section"><div className="mh-heading"><div><span className="kicker">MARKET HEALTH MONITOR · READ ONLY</span><h2>市場狀態與研究可信度</h2><p>資料日 {health.as_of_date} · 固定參考 {health.reference_period}</p></div><div className="mh-summary-status"><Status state={health.market_state} /><Status state={health.status} /></div></div><div className="mh-feature-grid">{health.market_features.map(row => <FeatureCard key={row.feature} row={row} events={health.current_signals}/>)}</div><p className="mh-note">ALL＝全部歷史成熟觸發事件；HIT＝原始方向命中事件。relative／conditional 沒有方向 HIT 定義，標示 UNKNOWN。HIT 範圍較窄不代表模型失敗，正式票不變。</p><div className="mh-mini-grid"><div><span>正式資格需保守／未知</span><strong>{affected.filter(r => r.formal_vote_eligible).length}</strong><small>變體，不是正式票數</small></div><div><span>研究需保守／未知</span><strong>{affected.filter(r => !r.formal_vote_eligible).length}</strong><small>研究用，不計票</small></div><div><span>參考資料</span><strong>{display(health.reference_status)}</strong><small>ALL 版本一致性／checksum</small></div><div><span>HIT 參考資料</span><strong>{display(health.hit_reference_status || "UNKNOWN")}</strong><small>{health.hit_projection_source === "LEGACY_READ_ONLY_REPLAY" ? "原發布觸發日數值唯讀重算" : "固定歷史 HIT subset"}</small></div></div>{compact && onOpen && <button className="mh-button" onClick={onOpen}>查看受影響訊號與歷史異常回顧 →</button>}</section>{!compact && <><section className="mh-section"><h2>五模組啟用與資料狀態</h2><div className="mh-table-wrap"><table className="mh-table"><thead><tr><th>模組</th><th>資料狀態</th><th>Registry</th><th>可正式計票</th><th>每日評估</th><th>實際正式 ledger</th><th>當前觸發變體</th><th>ALL CAUTION</th><th>ALL 未知／部分</th></tr></thead><tbody>{health.modules.map(r => <tr key={r.source}><td>{r.module}</td><td><Status state={r.data_status} /></td><td>{r.registry_variants}</td><td>{r.formal_variants}</td><td>{r.daily_variants}</td><td>{count(r.production_ledger_count)} 筆<br/>{display(r.production_ledger_state || "UNKNOWN")}</td><td>{r.current_matched_variants}</td><td>{r.caution_variants}</td><td>{r.unknown_variants}</td></tr>)}</tbody></table></div><p className="mh-note">CAUTION 與資料不足可重疊；NOT_ACTIVATED 不等於正常。實際正式 ledger 含未成熟，不代表全部歷史均已完整收錄。各特徵影響數以觸發日變體計算，可重疊，不是因果影響或票數。</p></section><section className="mh-section"><h2>目前需要保守解讀的證據</h2><p>今日新觸發及下一交易日（{health.next_target_date || "—"}）的證據，均以各自觸發日計算，而非套用今日市場狀態。</p><EvidenceTable rows={affected}/></section><section className="mh-section"><h2>實際績效監控（尚未校準）</h2><div className="mh-table-wrap"><table className="mh-table"><thead><tr><th>模組</th><th>來源</th><th>狀態</th><th>成熟日</th><th>HIT/成熟筆</th><th>最近20日 HIT</th><th>方向報酬</th><th>ES10</th></tr></thead><tbody>{health.performance.map(r => <tr key={`${r.source}/${r.origin}`}><td>{r.module}</td><td>{r.origin}</td><td><Status state={r.status}/></td><td>{r.status === "RESEARCH_ONLY" ? "—" : r.complete_days}</td><td>{count(r.hit_count)}/{count(r.matured_count)}</td><td>{pct(r.latest20_hit)}</td><td>{pct(r.latest20_directional_return,3)}</td><td>{pct(r.latest20_es10,3)}</td></tr>)}</tbody></table></div><p className="mh-note">完整成熟訊號日等權；同日多期限先平均，來源分開。20日描述性窗口不是正式停用門檻。</p></section><section className="mh-section"><h2>Retrospective｜異常市場回顧</h2><p>自 {health.retrospective_since} 起的可見 ledger 變體，按各自訊號日重算；可能使用事後修訂資料，非當時正式警報。</p><div className="mh-filters"><label>模組<select value={module} onChange={e => {setModule(e.target.value);setLimit(30);}}><option value="ALL">全部</option>{health.modules.map(m => <option key={m.source} value={m.source}>{m.module}</option>)}</select></label><label>訊號月份<select value={month} onChange={e => {setMonth(e.target.value);setLimit(30);}}><option value="ALL">全部</option>{months.map(m => <option key={m}>{m}</option>)}</select></label><label>來源<select value={origin} onChange={e => {setOrigin(e.target.value);setLimit(30);}}><option value="ALL">全部</option><option>PRODUCTION</option><option>BACKFILL</option></select></label><label className="mh-check"><input type="checkbox" checked={alertOnly} onChange={e => {setAlertOnly(e.target.checked);setLimit(30);}}/>只顯示警示／未知</label></div><p className="mh-note">符合 {filtered.length} 個變體事件、{new Set(filtered.map(r => r.signal_date)).size} 個訊號日；不同期限不是獨立樣本。</p><EvidenceTable rows={filtered.slice(0,limit)}/>{filtered.length > limit && <button className="mh-button" onClick={() => setLimit(n => n + 30)}>顯示更多（{Math.min(limit,filtered.length)}/{filtered.length}）</button>}</section><section className="mh-section"><h2>判讀限制</h2>{health.notes.map((note,i) => <p key={i} className="mh-note">{note}</p>)}</section></>}</div>;
}
