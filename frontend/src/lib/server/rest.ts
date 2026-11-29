import "server-only";
import { getToken } from "./auth";
import { cached } from "./cache";
import { getConfig, type AppConfig } from "./env";

const JOB_NAME = "stockout_radar_pipeline";
const STATUS_TTL_MS = 15_000;

export type RunSummary = {
  runId: number;
  state: string;
  result: string | null;
  startTime: number | null;
  endTime: number | null;
};

export type TaskState = { taskKey: string; state: string; result: string | null };
export type RunDetail = RunSummary & { tasks: TaskState[] };

export type Status = {
  workspaceReachable: boolean;
  identity: string | null;
  environment: string;
  warehouseState: string | null;
  /** False when the job does not exist yet (prod has none until M8). */
  jobDeployed: boolean;
  lastRuns: RunSummary[];
};

/** The pipeline job does not exist in this workspace. */
export class JobNotFoundError extends Error {
  constructor() {
    super(`Job ${JOB_NAME} is not deployed`);
    this.name = "JobNotFoundError";
  }
}

type ApiRun = {
  run_id: number;
  state?: { life_cycle_state?: string; result_state?: string };
  start_time?: number;
  end_time?: number;
  tasks?: { task_key: string; state?: { life_cycle_state?: string; result_state?: string } }[];
};

async function api<T>(cfg: AppConfig, path: string, init?: RequestInit): Promise<T> {
  const token = await getToken(cfg);
  const response = await fetch(`${cfg.host}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) throw new Error(`Databricks API ${path.split("?")[0]} failed (HTTP ${response.status})`);
  return (await response.json()) as T;
}

function toSummary(run: ApiRun): RunSummary {
  return {
    runId: run.run_id,
    state: run.state?.life_cycle_state ?? "UNKNOWN",
    result: run.state?.result_state ?? null,
    startTime: run.start_time ?? null,
    endTime: run.end_time ?? null,
  };
}

export async function findJobId(): Promise<number> {
  const cfg = getConfig();
  const body = await api<{ jobs?: { job_id: number }[] }>(
    cfg,
    `/api/2.2/jobs/list?name=${JOB_NAME}`,
  );
  const job = body.jobs?.[0];
  if (!job) throw new JobNotFoundError();
  return job.job_id;
}

export async function runPipeline(): Promise<{ runId: number }> {
  const cfg = getConfig();
  const jobId = await findJobId();
  const body = await api<{ run_id: number }>(cfg, "/api/2.2/jobs/run-now", {
    method: "POST",
    body: JSON.stringify({ job_id: jobId }),
  });
  return { runId: body.run_id };
}

export async function getRun(runId: number): Promise<RunDetail> {
  const cfg = getConfig();
  const run = await api<ApiRun>(cfg, `/api/2.2/jobs/runs/get?run_id=${encodeURIComponent(runId)}`);
  return {
    ...toSummary(run),
    tasks: (run.tasks ?? []).map((task) => ({
      taskKey: task.task_key,
      state: task.state?.life_cycle_state ?? "UNKNOWN",
      result: task.state?.result_state ?? null,
    })),
  };
}

async function loadStatus(cfg: AppConfig): Promise<Status> {
  const unreachable: Status = {
    workspaceReachable: false,
    identity: null,
    environment: cfg.environment,
    warehouseState: null,
    jobDeployed: false,
    lastRuns: [],
  };
  try {
    const [me, warehouse] = await Promise.all([
      api<{ displayName?: string; userName?: string }>(cfg, "/api/2.0/preview/scim/v2/Me"),
      api<{ state?: string }>(cfg, `/api/2.0/sql/warehouses/${cfg.warehouseId}`),
    ]);
    const status: Status = {
      workspaceReachable: true,
      identity: me.displayName ?? me.userName ?? null,
      environment: cfg.environment,
      warehouseState: warehouse.state ?? null,
      jobDeployed: false,
      lastRuns: [],
    };
    try {
      const jobId = await findJobId();
      const runs = await api<{ runs?: ApiRun[] }>(
        cfg,
        `/api/2.2/jobs/runs/list?job_id=${jobId}&limit=5`,
      );
      return { ...status, jobDeployed: true, lastRuns: (runs.runs ?? []).map(toSummary) };
    } catch (error) {
      if (error instanceof JobNotFoundError) return status;
      throw error;
    }
  } catch {
    return unreachable;
  }
}

/** Connection status from REST calls only (they do not start the warehouse). Never throws on network failure. */
export async function getStatus(): Promise<Status> {
  const cfg = getConfig();
  return cached(`status:${cfg.host}:${cfg.environment}`, STATUS_TTL_MS, () => loadStatus(cfg));
}
