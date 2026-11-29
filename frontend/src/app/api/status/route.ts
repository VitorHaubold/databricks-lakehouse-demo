import { errorResponse } from "@/lib/server/problems";
import { getStatus } from "@/lib/server/rest";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return Response.json(await getStatus());
  } catch (error) {
    return errorResponse(error);
  }
}
