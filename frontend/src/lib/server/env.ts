import "server-only";

export type AppConfig = {
  host: string;
  clientId: string;
  clientSecret: string;
  warehouseId: string;
  environment: Environment;
  catalog: string;
};

export type Environment = "dev" | "staging" | "prod";

const ENVIRONMENTS: readonly string[] = ["dev", "staging", "prod"];

const REQUIRED = [
  "DATABRICKS_HOST",
  "DATABRICKS_APP_CLIENT_ID",
  "DATABRICKS_APP_CLIENT_SECRET",
  "DATABRICKS_WAREHOUSE_ID",
  "STOCKOUT_RADAR_ENV",
] as const;

/** A setting is missing or invalid. The message names variables, never their values. */
export class ConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ConfigError";
  }
}

function normalizeHost(host: string): string {
  const withScheme = /^https?:\/\//.test(host) ? host : `https://${host}`;
  return withScheme.replace(/\/+$/, "");
}

/** Read the settings on demand (never at module load, so `next build` needs no values). */
export function getConfig(): AppConfig {
  const missing = REQUIRED.filter((name) => !process.env[name]);
  if (missing.length > 0) {
    throw new ConfigError(`Missing ${missing.join(", ")}`);
  }
  const environment = process.env.STOCKOUT_RADAR_ENV as string;
  if (!ENVIRONMENTS.includes(environment)) {
    throw new ConfigError("STOCKOUT_RADAR_ENV must be dev, staging or prod");
  }
  return {
    host: normalizeHost(process.env.DATABRICKS_HOST as string),
    clientId: process.env.DATABRICKS_APP_CLIENT_ID as string,
    clientSecret: process.env.DATABRICKS_APP_CLIENT_SECRET as string,
    warehouseId: process.env.DATABRICKS_WAREHOUSE_ID as string,
    environment: environment as Environment,
    catalog: `${environment}_supply_chain`,
  };
}
