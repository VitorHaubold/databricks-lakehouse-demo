import { errorResponse, isTableNotFound } from "@/lib/server/problems";
import { getRisk } from "@/lib/server/queries";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const filters = {
    store: searchParams.get("store") || undefined,
    item: searchParams.get("item") || undefined,
    level: searchParams.get("level") || undefined,
  };
  try {
    return Response.json({ rows: await getRisk(filters) });
  } catch (error) {
    if (isTableNotFound(error)) return Response.json({ rows: [] });
    return errorResponse(error);
  }
}
