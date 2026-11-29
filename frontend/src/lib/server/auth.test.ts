import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getToken } from "./auth";
import type { AppConfig } from "./env";

const cfg: AppConfig = {
  host: "https://dbc-1234.cloud.databricks.com",
  clientId: "cid",
  clientSecret: "csecret",
  warehouseId: "wh-1",
  environment: "prod",
  catalog: "prod_supply_chain",
};

function tokenResponse(token: string) {
  return new Response(JSON.stringify({ access_token: token, expires_in: 3600 }), { status: 200 });
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("getToken", () => {
  it("getToken caches until expiry", async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValueOnce(tokenResponse("t1"))
      .mockResolvedValueOnce(tokenResponse("t2"));

    expect(await getToken(cfg, fetchFn)).toBe("t1");
    vi.advanceTimersByTime(3500 * 1000);
    expect(await getToken(cfg, fetchFn)).toBe("t1");
    expect(fetchFn).toHaveBeenCalledTimes(1);

    // 60 s before expiry the token is renewed.
    vi.advanceTimersByTime(50 * 1000);
    expect(await getToken(cfg, fetchFn)).toBe("t2");
    expect(fetchFn).toHaveBeenCalledTimes(2);

    const [url, init] = fetchFn.mock.calls[0];
    expect(url).toBe("https://dbc-1234.cloud.databricks.com/oidc/v1/token");
    expect(init.method).toBe("POST");
    expect(String(init.body)).toBe("grant_type=client_credentials&scope=all-apis");
    expect(init.headers.Authorization).toBe(`Basic ${Buffer.from("cid:csecret").toString("base64")}`);
  });
});
