import { describe, expect, it, vi } from "vitest";

// Fake of the external @databricks/sql driver; the route must not reach Databricks for a bad id.
vi.mock("@databricks/sql", () => ({ DBSQLClient: class {} }));

import { GET } from "./route";

describe("GET /api/pipeline/runs/[runId]", () => {
  it("rejects a run id that is not digits", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    for (const runId of ["abc", "12abc", "1/../2", ""]) {
      const response = await GET(new Request("http://localhost/x"), { params: Promise.resolve({ runId }) });
      expect(response.status).toBe(400);
    }
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
