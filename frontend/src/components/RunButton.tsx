"use client";

import { useEffect, useState } from "react";
import { chipClass, runLabel } from "@/lib/format";

type Task = { taskKey: string; state: string; result: string | null };
type Run = { runId: number; state: string; result: string | null; tasks: Task[] };

const POLL_MS = 10_000;
const ACTIVE = ["PENDING", "QUEUED", "RUNNING", "TERMINATING", "BLOCKED", "WAITING_FOR_RETRY"];

async function readJson(response: Response): Promise<Record<string, unknown>> {
  const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  if (!response.ok) throw new Error(typeof body.error === "string" ? body.error : "Request failed");
  return body;
}

/** Starts the pipeline job through the app's own API and polls the run every 10 s while it is active. */
export function RunButton({ deployed }: { deployed: boolean }) {
  const [run, setRun] = useState<Run | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const active = run !== null && ACTIVE.includes(run.state);

  useEffect(() => {
    if (!run || !active) return;
    const timer = setTimeout(async () => {
      try {
        setRun((await readJson(await fetch(`/api/pipeline/runs/${run.runId}`))) as unknown as Run);
        setError(null);
      } catch (problem) {
        setError(problem instanceof Error ? problem.message : "Could not refresh the run");
        setAttempt((count) => count + 1);
      }
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [run, active, attempt]);

  async function start() {
    setStarting(true);
    setError(null);
    try {
      const body = await readJson(await fetch("/api/pipeline/run", { method: "POST" }));
      setRun({ runId: Number(body.runId), state: "PENDING", result: null, tasks: [] });
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not start the run");
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="runner">
      <button className="btn" type="button" onClick={start} disabled={!deployed || starting || active}>
        {active ? "Running…" : "Run pipeline"}
      </button>
      {!deployed ? <span className="hint">The job is not deployed in this environment.</span> : null}
      {error ? (
        <span className="hint warn" role="alert">
          {error}
        </span>
      ) : null}
      {run ? (
        <div className="panel run-detail" aria-live="polite">
          <h3>
            Run {run.runId} <span className={`chip ${chipClass(run.state, run.result)}`}>{runLabel(run.state, run.result)}</span>
          </h3>
          {run.tasks.length > 0 ? (
            <ul className="tasks">
              {run.tasks.map((task) => (
                <li key={task.taskKey}>
                  <code>{task.taskKey}</code>
                  <span className={`chip ${chipClass(task.state, task.result)}`}>{runLabel(task.state, task.result)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="cap">Waiting for the first task states.</p>
          )}
        </div>
      ) : null}
    </div>
  );
}
