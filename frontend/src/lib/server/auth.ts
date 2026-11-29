import "server-only";
import type { AppConfig } from "./env";

const RENEW_BEFORE_MS = 60_000;
const tokens = new Map<string, { token: string; expiresAt: number }>();

/** OAuth M2M access token for the app service principal, cached until 60 s before it expires. */
export async function getToken(cfg: AppConfig, fetchFn: typeof fetch = fetch): Promise<string> {
  const key = `${cfg.host}|${cfg.clientId}`;
  const hit = tokens.get(key);
  if (hit && hit.expiresAt - RENEW_BEFORE_MS > Date.now()) return hit.token;

  const basic = Buffer.from(`${cfg.clientId}:${cfg.clientSecret}`).toString("base64");
  const response = await fetchFn(`${cfg.host}/oidc/v1/token`, {
    method: "POST",
    headers: {
      Authorization: `Basic ${basic}`,
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: "grant_type=client_credentials&scope=all-apis",
  });
  if (!response.ok) throw new Error(`Token request failed (HTTP ${response.status})`);
  const body = (await response.json()) as { access_token: string; expires_in: number };
  tokens.set(key, { token: body.access_token, expiresAt: Date.now() + body.expires_in * 1000 });
  return body.access_token;
}
