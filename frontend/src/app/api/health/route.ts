export const dynamic = "force-dynamic";

/** Liveness only: no Databricks call and no settings read. */
export function GET() {
  return Response.json({ ok: true });
}
