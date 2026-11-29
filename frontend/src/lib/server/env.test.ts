import { afterEach, describe, expect, it, vi } from "vitest";
import { ConfigError, getConfig } from "./env";

const NAMES = [
  "DATABRICKS_HOST",
  "DATABRICKS_APP_CLIENT_ID",
  "DATABRICKS_APP_CLIENT_SECRET",
  "DATABRICKS_WAREHOUSE_ID",
  "STOCKOUT_RADAR_ENV",
];

function setAll(overrides: Record<string, string> = {}) {
  const values: Record<string, string> = {
    DATABRICKS_HOST: "dbc-1234.cloud.databricks.com/",
    DATABRICKS_APP_CLIENT_ID: "client-id-value",
    DATABRICKS_APP_CLIENT_SECRET: "super-secret-value",
    DATABRICKS_WAREHOUSE_ID: "wh-1",
    STOCKOUT_RADAR_ENV: "prod",
    ...overrides,
  };
  for (const name of NAMES) vi.stubEnv(name, values[name]);
}

afterEach(() => vi.unstubAllEnvs());

describe("getConfig", () => {
  it("getConfig reports missing names without values", () => {
    setAll({ DATABRICKS_APP_CLIENT_ID: "", DATABRICKS_WAREHOUSE_ID: "" });
    let error: unknown;
    try {
      getConfig();
    } catch (e) {
      error = e;
    }
    expect(error).toBeInstanceOf(ConfigError);
    const message = (error as Error).message;
    expect(message).toContain("DATABRICKS_APP_CLIENT_ID");
    expect(message).toContain("DATABRICKS_WAREHOUSE_ID");
    expect(message).not.toContain("super-secret-value");
    expect(message).not.toContain("dbc-1234");
  });

  it("builds the catalog and normalizes the host", () => {
    setAll({ STOCKOUT_RADAR_ENV: "staging" });
    const cfg = getConfig();
    expect(cfg.catalog).toBe("staging_supply_chain");
    expect(cfg.host).toBe("https://dbc-1234.cloud.databricks.com");
  });

  it("rejects an environment that is not dev, staging or prod", () => {
    setAll({ STOCKOUT_RADAR_ENV: "prod; DROP" });
    expect(() => getConfig()).toThrow(ConfigError);
  });
});
