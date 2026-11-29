import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ENV = {
  DATABRICKS_HOST: "https://dbc-1234.cloud.databricks.com",
  DATABRICKS_APP_CLIENT_ID: "cid",
  DATABRICKS_APP_CLIENT_SECRET: "csecret",
  DATABRICKS_WAREHOUSE_ID: "wh-1",
  STOCKOUT_RADAR_ENV: "prod",
};

// Fake of the external @databricks/sql driver: records every statement it is asked to run.
const executed: { sql: string; namedParameters: Record<string, string> }[] = [];
const closed = { session: 0, client: 0 };

vi.mock("@databricks/sql", () => ({
  DBSQLClient: class {
    async connect() {
      return this;
    }
    async openSession() {
      return {
        executeStatement: async (sql: string, options: { namedParameters: Record<string, string> }) => {
          executed.push({ sql, namedParameters: options.namedParameters });
          return { fetchAll: async () => [{ store_id: "CA_1", run_id: "123" }], close: async () => undefined };
        },
        close: async () => {
          closed.session += 1;
        },
      };
    }
    async close() {
      closed.client += 1;
    }
  },
}));

async function loadQueries() {
  vi.resetModules();
  return import("./queries");
}

beforeEach(() => {
  executed.length = 0;
  closed.session = 0;
  closed.client = 0;
  for (const [name, value] of Object.entries(ENV)) vi.stubEnv(name, value);
});
afterEach(() => vi.unstubAllEnvs());

describe("getRisk", () => {
  it("getRisk rejects an invalid level", async () => {
    const { getRisk, ValidationError } = await loadQueries();
    await expect(getRisk({ level: "critical" })).rejects.toBeInstanceOf(ValidationError);
    await expect(getRisk({ store: "CA_1'; DROP TABLE x;--" })).rejects.toBeInstanceOf(ValidationError);
    await expect(getRisk({ item: "not an item" })).rejects.toBeInstanceOf(ValidationError);
    expect(executed).toHaveLength(0);
  });

  it("getRisk passes filters as bound parameters", async () => {
    const { getRisk } = await loadQueries();
    const rows = await getRisk({ store: "CA_1", item: "FOODS_3_090", level: "high" });

    expect(rows).toEqual([{ store_id: "CA_1", run_id: "123" }]);
    expect(executed).toHaveLength(1);
    const { sql, namedParameters } = executed[0];
    expect(namedParameters).toEqual({ store: "CA_1", item: "FOODS_3_090", level: "high" });
    expect(sql).toContain("prod_supply_chain.stockout_radar_gold.vw_stockout_risk_latest");
    expect(sql).toContain("store_id = :store");
    expect(sql).toContain("ORDER BY p_stockout DESC");
    expect(sql).toContain("LIMIT 500");
    for (const value of ["CA_1", "FOODS_3_090", "high"]) expect(sql).not.toContain(value);
    expect(closed).toEqual({ session: 1, client: 1 });
  });
});

describe("getQuality", () => {
  it("getQuality reads the latest run from ops tables with a bound run id", async () => {
    const { getQuality } = await loadQueries();
    await getQuality();

    const [first, ...rest] = executed;
    expect(first.sql).toContain("prod_supply_chain.stockout_radar_ops.pipeline_runs");
    expect(rest.length).toBeGreaterThanOrEqual(4);
    for (const statement of rest.filter((s) => s.sql.includes("run_id = :run_id"))) {
      expect(Object.keys(statement.namedParameters)).toEqual(["run_id"]);
    }
  });
});
