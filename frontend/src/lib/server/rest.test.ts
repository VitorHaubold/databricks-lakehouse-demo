import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ENV = {
  DATABRICKS_HOST: "https://dbc-1234.cloud.databricks.com",
  DATABRICKS_APP_CLIENT_ID: "cid",
  DATABRICKS_APP_CLIENT_SECRET: "csecret",
  DATABRICKS_WAREHOUSE_ID: "wh-1",
  STOCKOUT_RADAR_ENV: "prod",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

// The token and status caches live in module state, so each test imports a fresh copy.
async function loadRest() {
  vi.resetModules();
  return import("./rest");
}

beforeEach(() => {
  for (const [name, value] of Object.entries(ENV)) vi.stubEnv(name, value);
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("getStatus", () => {
  it("getStatus maps STOPPED warehouse and run states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/oidc/v1/token")) return json({ access_token: "t", expires_in: 3600 });
        if (url.includes("/scim/v2/Me")) return json({ displayName: "sp_stockout_radar_app" });
        if (url.includes("/sql/warehouses/wh-1")) return json({ state: "STOPPED" });
        if (url.includes("/jobs/list")) return json({ jobs: [{ job_id: 42 }] });
        if (url.includes("/jobs/runs/list")) {
          return json({
            runs: [
              {
                run_id: 7,
                state: { life_cycle_state: "TERMINATED", result_state: "SUCCESS" },
                start_time: 1000,
                end_time: 5000,
              },
              { run_id: 8, state: { life_cycle_state: "RUNNING" }, start_time: 6000 },
            ],
          });
        }
        return json({}, 404);
      }),
    );
    const { getStatus } = await loadRest();
    const status = await getStatus();

    expect(status).toMatchObject({
      workspaceReachable: true,
      identity: "sp_stockout_radar_app",
      environment: "prod",
      warehouseState: "STOPPED",
      jobDeployed: true,
    });
    expect(status.lastRuns).toEqual([
      { runId: 7, state: "TERMINATED", result: "SUCCESS", startTime: 1000, endTime: 5000 },
      { runId: 8, state: "RUNNING", result: null, startTime: 6000, endTime: null },
    ]);
  });

  it("getStatus reports unreachable workspace on network error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("fetch failed");
      }),
    );
    const { getStatus } = await loadRest();
    const status = await getStatus();

    expect(status.workspaceReachable).toBe(false);
    expect(status.identity).toBeNull();
    expect(status.warehouseState).toBeNull();
    expect(status.lastRuns).toEqual([]);
  });

  it("getStatus reports no job when the job is not deployed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/oidc/v1/token")) return json({ access_token: "t", expires_in: 3600 });
        if (url.includes("/scim/v2/Me")) return json({ userName: "app-id" });
        if (url.includes("/sql/warehouses/")) return json({ state: "RUNNING" });
        if (url.includes("/jobs/list")) return json({});
        return json({}, 404);
      }),
    );
    const { getStatus } = await loadRest();
    const status = await getStatus();

    expect(status).toMatchObject({ workspaceReachable: true, jobDeployed: false, lastRuns: [] });
  });
});
