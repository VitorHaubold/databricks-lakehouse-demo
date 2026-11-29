import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Fake of the external @databricks/sql driver: records statements so we can prove none ran.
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
          return { fetchAll: async () => [], close: async () => undefined };
        },
        close: async () => undefined,
      };
    }
    async close() {}
  },
}));

import { GET } from "./route";

beforeEach(() => {
  executed.length = 0;
  vi.stubEnv("DATABRICKS_HOST", "https://dbc-1234.cloud.databricks.com");
  vi.stubEnv("DATABRICKS_APP_CLIENT_ID", "cid");
  vi.stubEnv("DATABRICKS_APP_CLIENT_SECRET", "csecret");
  vi.stubEnv("DATABRICKS_WAREHOUSE_ID", "wh-1");
  vi.stubEnv("STOCKOUT_RADAR_ENV", "prod");
});
afterEach(() => vi.unstubAllEnvs());

describe("GET /api/risk", () => {
  it("returns 400 for an invalid level and runs no query", async () => {
    const response = await GET(new Request("http://localhost/api/risk?level=critical"));
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ error: "Invalid level (high, medium or low)" });
    expect(executed).toHaveLength(0);
  });
});
