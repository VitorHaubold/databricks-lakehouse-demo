import "server-only";
import { ConfigError } from "./env";
import { ValidationError } from "./queries";
import { JobNotFoundError } from "./rest";

const NOT_FOUND = /TABLE_OR_VIEW_NOT_FOUND|SCHEMA_NOT_FOUND|CATALOG_NOT_FOUND|NO_SUCH_CATALOG/;
const NETWORK = /fetch failed|ENOTFOUND|ECONNREFUSED|ECONNRESET|ETIMEDOUT|EAI_AGAIN|network/i;
const OWN_MESSAGE = /^(Databricks API|Token request failed)/;

export type Loaded<T> =
  | { state: "ok"; data: T }
  | { state: "empty" }
  | { state: "error"; message: string };

/** The SQL error says the table, view or schema does not exist (yet). */
export function isTableNotFound(error: unknown): boolean {
  return error instanceof Error && NOT_FOUND.test(error.message);
}

/** A message that is safe to show: names of settings and HTTP codes, never tokens or raw errors. */
export function describeError(error: unknown): string {
  if (error instanceof ConfigError || error instanceof ValidationError) return error.message;
  if (error instanceof JobNotFoundError) return "The pipeline job is not deployed";
  const message = error instanceof Error ? error.message : "";
  const cause = error instanceof Error ? String(error.cause ?? "") : "";
  if (OWN_MESSAGE.test(message)) return message;
  if (NETWORK.test(message) || NETWORK.test(cause)) return "Workspace unreachable";
  return "Databricks request failed";
}

/** Run a loader for a view: a missing table is an empty state, any other failure a safe message. */
export async function load<T>(loader: () => Promise<T>): Promise<Loaded<T>> {
  try {
    return { state: "ok", data: await loader() };
  } catch (error) {
    if (isTableNotFound(error)) return { state: "empty" };
    return { state: "error", message: describeError(error) };
  }
}

/** The HTTP status for a failed route: 400 for a bad request value, 404 for no job, 500 for config, 502 otherwise. */
export function errorResponse(error: unknown): Response {
  let status = 502;
  if (error instanceof ValidationError) status = 400;
  else if (error instanceof JobNotFoundError) status = 404;
  else if (error instanceof ConfigError) status = 500;
  return Response.json({ error: describeError(error) }, { status });
}
