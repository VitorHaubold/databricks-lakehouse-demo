import "server-only";
import { DBSQLClient } from "@databricks/sql";
import { getConfig } from "./env";

type Row = Record<string, unknown>;

// Drivers return BIGINT as bigint or Int64 and dates as Date; make rows JSON-safe.
function plain(value: unknown): unknown {
  if (typeof value === "bigint") return Number(value);
  if (value instanceof Date) return value.toISOString();
  if (value && typeof value === "object" && "toNumber" in value) {
    return (value as { toNumber(): number }).toNumber();
  }
  return value;
}

/**
 * Run one statement on the warehouse. Values go in `params` as named parameters
 * (`:name` in the SQL text); the session is always closed.
 */
export async function query<T>(sql: string, params: Record<string, string> = {}): Promise<T[]> {
  const cfg = getConfig();
  const client = new DBSQLClient();
  try {
    await client.connect({
      host: cfg.host.replace(/^https?:\/\//, ""),
      path: `/sql/1.0/warehouses/${cfg.warehouseId}`,
      authType: "databricks-oauth",
      oauthClientId: cfg.clientId,
      oauthClientSecret: cfg.clientSecret,
    });
    const session = await client.openSession();
    try {
      const operation = await session.executeStatement(sql, { namedParameters: params });
      try {
        const rows = (await operation.fetchAll()) as Row[];
        return rows.map(
          (row) => Object.fromEntries(Object.entries(row).map(([k, v]) => [k, plain(v)])) as T,
        );
      } finally {
        await operation.close();
      }
    } finally {
      await session.close();
    }
  } finally {
    await client.close();
  }
}
