import { errorResponse } from "@/lib/server/problems";
import { getRun } from "@/lib/server/rest";

export const dynamic = "force-dynamic";

const RUN_ID = /^\d{1,18}$/;

export async function GET(_request: Request, context: { params: Promise<{ runId: string }> }) {
  const { runId } = await context.params;
  if (!RUN_ID.test(runId)) return Response.json({ error: "runId must be digits" }, { status: 400 });
  try {
    return Response.json(await getRun(Number(runId)));
  } catch (error) {
    return errorResponse(error);
  }
}
