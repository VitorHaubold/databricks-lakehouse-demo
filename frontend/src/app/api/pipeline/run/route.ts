import { errorResponse } from "@/lib/server/problems";
import { runPipeline } from "@/lib/server/rest";

export const dynamic = "force-dynamic";

// Only POST is exported, so Next answers every other method with 405.
export async function POST() {
  try {
    return Response.json(await runPipeline());
  } catch (error) {
    return errorResponse(error);
  }
}
