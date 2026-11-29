import { errorResponse, isTableNotFound } from "@/lib/server/problems";
import { getQuality } from "@/lib/server/queries";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return Response.json(await getQuality());
  } catch (error) {
    if (isTableNotFound(error)) return Response.json({ empty: true });
    return errorResponse(error);
  }
}
