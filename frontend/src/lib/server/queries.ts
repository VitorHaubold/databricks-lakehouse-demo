import "server-only";
import { cached } from "./cache";
import { getConfig } from "./env";
import { query } from "./sql";

const CACHE_TTL_MS = 60_000;
const MAX_RISK_ROWS = 500;

const STORE_PATTERN = /^[A-Z]{2}_\d$/;
const ITEM_PATTERN = /^[A-Z]+_\d+_\d+$/;
const LEVELS = ["high", "medium", "low"] as const;

export type RiskLevel = (typeof LEVELS)[number];
export type RiskFilters = { store?: string; item?: string; level?: string };

/** A request value is not allowed. The message is safe to show. */
export class ValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValidationError";
  }
}

export type RiskRow = {
  as_of_date: string;
  store_id: string;
  state_id: string | null;
  item_id: string;
  dept_id: string | null;
  category_id: string | null;
  on_hand_units: number;
  inbound_units_7d: number;
  forecast_units_7d: number;
  days_of_cover: number | null;
  est_stockout_date: string | null;
  p_stockout: number;
  risk_level: RiskLevel;
  top_reason: string | null;
  data_source: string;
};

export type DqResult = {
  table_name: string;
  rule_name: string;
  rows_checked: number;
  rows_failed: number;
  passed: boolean;
};
export type QuarantineCount = { source_table: string; rule_name: string; rows_quarantined: number };
export type Reconciliation = {
  check_name: string;
  legacy_value: number;
  lakehouse_value: number;
  matches: boolean;
};
export type PipelineRun = {
  run_id: string;
  task_name: string;
  env: string;
  rows_in: number;
  rows_out: number;
  status: string;
  started_ts: string;
  finished_ts: string;
};
export type Quality = {
  runId: string | null;
  dqResults: DqResult[];
  quarantine: QuarantineCount[];
  reconciliation: Reconciliation[];
  runs: PipelineRun[];
};

function validated(filters: RiskFilters): Record<string, string> {
  const params: Record<string, string> = {};
  if (filters.store !== undefined) {
    if (!STORE_PATTERN.test(filters.store)) throw new ValidationError("Invalid store");
    params.store = filters.store;
  }
  if (filters.item !== undefined) {
    if (!ITEM_PATTERN.test(filters.item)) throw new ValidationError("Invalid item");
    params.item = filters.item;
  }
  if (filters.level !== undefined) {
    if (!(LEVELS as readonly string[]).includes(filters.level)) {
      throw new ValidationError("Invalid level (high, medium or low)");
    }
    params.level = filters.level;
  }
  return params;
}

/** Latest stockout risk, most likely stockouts first. Values are bound parameters; only the catalog is in the text. */
export async function getRisk(filters: RiskFilters = {}): Promise<RiskRow[]> {
  const params = validated(filters);
  const { catalog } = getConfig();
  const conditions = [
    params.store !== undefined ? "store_id = :store" : null,
    params.item !== undefined ? "item_id = :item" : null,
    params.level !== undefined ? "risk_level = :level" : null,
  ].filter((condition) => condition !== null);
  const where = conditions.length > 0 ? ` WHERE ${conditions.join(" AND ")}` : "";
  const sql =
    `SELECT * FROM ${catalog}.stockout_radar_gold.vw_stockout_risk_latest${where}` +
    ` ORDER BY p_stockout DESC LIMIT ${MAX_RISK_ROWS}`;
  const key = `risk:${catalog}:${JSON.stringify(params)}`;
  return cached(key, CACHE_TTL_MS, () => query<RiskRow>(sql, params));
}

async function loadQuality(catalog: string): Promise<Quality> {
  const ops = `${catalog}.stockout_radar_ops`;
  const latest = await query<{ run_id: string }>(
    `SELECT run_id FROM ${ops}.pipeline_runs GROUP BY run_id ORDER BY max(started_ts) DESC LIMIT 1`,
  );
  const runId = latest[0]?.run_id ?? null;
  const runs = await query<PipelineRun>(
    `SELECT run_id, task_name, env, rows_in, rows_out, status, started_ts, finished_ts` +
      ` FROM ${ops}.pipeline_runs ORDER BY started_ts DESC LIMIT 10`,
  );
  if (runId === null) return { runId, dqResults: [], quarantine: [], reconciliation: [], runs };

  const params = { run_id: runId };
  const [dqResults, quarantine, reconciliation] = await Promise.all([
    query<DqResult>(
      `SELECT table_name, rule_name, rows_checked, rows_failed, passed FROM ${ops}.dq_results` +
        ` WHERE run_id = :run_id ORDER BY table_name, rule_name`,
      params,
    ),
    query<QuarantineCount>(
      `SELECT source_table, rule_name, count(*) AS rows_quarantined FROM ${ops}.quarantine` +
        ` WHERE run_id = :run_id GROUP BY source_table, rule_name ORDER BY source_table, rule_name`,
      params,
    ),
    query<Reconciliation>(
      `SELECT check_name, legacy_value, lakehouse_value, matches FROM ${ops}.reconciliation` +
        ` WHERE run_id = :run_id ORDER BY check_name`,
      params,
    ),
  ]);
  return { runId, dqResults, quarantine, reconciliation, runs };
}

/** Data quality of the last pipeline run (the latest `run_id` in `ops.pipeline_runs`). */
export async function getQuality(): Promise<Quality> {
  const { catalog } = getConfig();
  return cached(`quality:${catalog}`, CACHE_TTL_MS, () => loadQuality(catalog));
}
