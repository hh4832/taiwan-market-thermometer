import { enrichLegacyHealth, verifyReferences, VERSION, LEGACY_ALL_SHA } from "./market-health-hit.mjs";
const RAW_PAYLOAD = "https://raw.githubusercontent.com/hh4832/taiwan-market-thermometer/main/public/data/work_site_payload.json";

const requiredSections = ["provenance", "forecast_calendar", "target_date_calendar", "latest_signals", "historical_validation", "research_evidence", "system_health"];
const forecastSections = ["next_trading_day_forecast", "current_day_validation", "post_close_forward_signals", "signal_identity"];
const supportedSchemas = new Set(["1.0", "1.1"]);

export async function GET() {
  try {
    const response = await fetch(RAW_PAYLOAD, { cache: "no-store", headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`GitHub publication returned ${response.status}`);
    const payload = await response.json() as Record<string, unknown>;
    if (!supportedSchemas.has(String(payload.schema_version)) || requiredSections.some(section => !(section in payload))) throw new Error("GitHub publication schema is invalid");
    if (payload.schema_version === "1.1" && forecastSections.some(section => !(section in payload))) throw new Error("GitHub forecast publication schema is incomplete");
    const provenance = payload.provenance as Record<string, unknown> | undefined;
    if (!provenance || provenance.pipeline_status !== "SUCCESS" || provenance.freshness !== "FRESH") throw new Error("GitHub publication provenance is not publishable");
    const health = payload.market_health as Record<string, unknown> | undefined;
    if (health?.mode === "READ_ONLY_SHADOW" && health.as_of_date === provenance.data_date && health.schema_version === 1 &&
        health.hit_reference_version !== VERSION && health.hit_reference_version !== "PHASE_E_EVIDENCE_HIT_V1" && Array.isArray(health.current_signals) && Array.isArray(health.retrospective) && Array.isArray(health.market_features)) {
      // A pre-upgrade snapshot can be enriched using the exact verified references.
      // Keep publication run provenance and canonical sections unchanged.
      try {
        const root = "https://raw.githubusercontent.com/hh4832/taiwan-market-thermometer/main/data/reference/";
        const suffix = health.reference_sha256 === LEGACY_ALL_SHA ? "_59" : "";
        const [all, hit] = await Promise.all([fetch(root + "phase_e_health_reference" + suffix + ".csv", {cache:"no-store"}), fetch(root + "phase_e_health_hit_reference" + suffix + ".csv", {cache:"no-store"})]);
        if (!all.ok || !hit.ok) throw new Error("reference unavailable");
        const refs = await verifyReferences(await all.text(), await hit.text());
        payload.market_health = enrichLegacyHealth(health, refs);
      } catch {
        try { payload.market_health = enrichLegacyHealth(health, new Map()); } catch { /* preserve original payload */ }
      }
    }
    return Response.json(payload, { headers: { "Cache-Control": "no-store, max-age=0" } });
  } catch (error) {
    const message = error instanceof Error ? error.message : "publication payload unavailable";
    return Response.json({ status: "DATA_UNAVAILABLE", message }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
