import { readFileSync } from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
// The producer owns the contract, in the jobs repo; `dq_checks` asserts it in every environment.
// JOBS_ROOT is that repo's checkout; by default it sits next to this one (as for `make tf-plan-project`).
const JOBS_ROOT =
  process.env.JOBS_ROOT ??
  path.resolve(import.meta.dirname, "../../../../../databricks-lakehouse-demo-jobs");
const CONTRACT: Record<string, Record<string, string>> = JSON.parse(
  readFileSync(path.join(JOBS_ROOT, "jobs/stockout_risk/contract.json"), "utf8"),
);

const executed: string[] = [];

vi.mock("@databricks/sql", () => ({
  DBSQLClient: class {
    async connect() {
      return this;
    }
    async openSession() {
      return {
        executeStatement: async (sql: string) => {
          executed.push(sql);
          return { fetchAll: async () => [{ run_id: "123" }], close: async () => undefined };
        },
        close: async () => undefined,
      };
    }
    async close() {}
  },
}));

// Each row type of queries.ts and the table or view whose columns it maps.
const ROW_TYPES: Record<string, string> = {
  RiskRow: "stockout_risk.vw_stockout_risk_latest",
  DqResult: "ops.dq_results",
  QuarantineCount: "ops.quarantine",
  Reconciliation: "ops.reconciliation",
  PipelineRun: "ops.pipeline_runs",
};
const SQL_WORDS = new Set(
  ["select", "from", "where", "and", "group", "by", "order", "desc", "asc", "limit", "as", "count", "max"],
);

/** Every column name a statement mentions, without keywords, parameters, aliases and the table itself. */
function columnsOf(sql: string): string[] {
  const words = sql
    .replace(/[\w]+\.[\w]+\.[\w]+/, " ")
    .replace(/:\w+/g, " ")
    .replace(/\bAS\s+\w+/gi, " ")
    .match(/[a-z_][a-z0-9_]*/gi);
  return (words ?? []).filter((word) => !SQL_WORDS.has(word.toLowerCase()));
}

function tableOf(sql: string): string {
  const match = sql.match(/prod_supply_chain\.(\w+\.\w+)/);
  if (!match) throw new Error(`No table in: ${sql}`);
  return match[1];
}

async function runQueries() {
  vi.stubEnv("DATABRICKS_HOST", "https://dbc-1234.cloud.databricks.com");
  vi.stubEnv("DATABRICKS_APP_CLIENT_ID", "cid");
  vi.stubEnv("DATABRICKS_APP_CLIENT_SECRET", "csecret");
  vi.stubEnv("DATABRICKS_WAREHOUSE_ID", "wh-1");
  vi.stubEnv("STOCKOUT_RADAR_ENV", "prod");
  vi.resetModules();
  const { getRisk, getQuality } = await import("./queries");
  await getRisk({ store: "CA_1", item: "FOODS_3_090", level: "high" });
  await getQuality();
}

beforeEach(() => {
  executed.length = 0;
});

describe("consumer contract", () => {
  it("every column a query uses is listed in jobs/stockout_risk/contract.json", async () => {
    await runQueries();

    expect(executed.length).toBeGreaterThanOrEqual(5);
    for (const sql of executed) {
      const table = tableOf(sql);
      expect(CONTRACT[table], `${table} is not in the contract`).toBeDefined();
      for (const column of columnsOf(sql)) {
        expect(Object.keys(CONTRACT[table]), `${column} of ${table}`).toContain(column);
      }
    }
    // The risk view is read in full: the contract is what its row type relies on.
    expect(new Set(executed.map(tableOf))).toEqual(new Set(Object.keys(CONTRACT)));
  });

  it("every field of a row type is a contract column or a computed alias", async () => {
    await runQueries();
    const source = readFileSync(path.resolve(import.meta.dirname, "queries.ts"), "utf8");
    const aliases = executed.flatMap((sql) => [...sql.matchAll(/\bAS\s+(\w+)/gi)].map((m) => m[1]));

    for (const [type, table] of Object.entries(ROW_TYPES)) {
      const body = source.match(new RegExp(`export type ${type} = \\{([^}]*)\\}`))?.[1];
      expect(body, `type ${type}`).toBeDefined();
      const fields = [...body!.matchAll(/(\w+)\??:/g)].map((m) => m[1]);
      expect(fields.length).toBeGreaterThan(0);
      for (const field of fields) {
        if (!aliases.includes(field)) expect(Object.keys(CONTRACT[table]), `${type}.${field}`).toContain(field);
      }
    }
  });
});
