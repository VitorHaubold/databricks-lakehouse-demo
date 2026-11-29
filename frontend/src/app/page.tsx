import { Problem } from "@/components/Notices";
import { RunButton } from "@/components/RunButton";
import { chipClass, formatDuration, formatTime, runLabel } from "@/lib/format";
import { getConfig } from "@/lib/server/env";
import { load } from "@/lib/server/problems";
import { getStatus } from "@/lib/server/rest";

export const dynamic = "force-dynamic";

export default async function StatusPage() {
  const result = await load(async () => ({ status: await getStatus(), catalog: getConfig().catalog }));
  if (result.state !== "ok") {
    return (
      <>
        <h1>Status</h1>
        <Problem message={result.state === "error" ? result.message : "Status unavailable"} />
      </>
    );
  }
  const { status, catalog } = result.data;
  const last = status.lastRuns[0];
  return (
    <>
      <div className="head">
        <h1>Status</h1>
        <RunButton deployed={status.jobDeployed} />
      </div>
      {!status.workspaceReachable ? <Problem message="Workspace unreachable" /> : null}
      <div className="tiles">
        <div className="tile">
          <div className="l">Workspace</div>
          <div className={`v small ${status.workspaceReachable ? "ok" : "hi"}`}>
            {status.workspaceReachable ? "Reachable" : "Unreachable"}
          </div>
          <div className="d">identity: {status.identity ?? "—"}</div>
        </div>
        <div className="tile">
          <div className="l">Environment</div>
          <div className="v small">{status.environment}</div>
          <div className="d">{catalog}</div>
        </div>
        <div className="tile">
          <div className="l">Warehouse</div>
          <div className="v small">{status.warehouseState ?? "—"}</div>
          <div className="d">wakes on the first SQL query</div>
        </div>
        <div className="tile">
          <div className="l">Pipeline job</div>
          <div className={`v small ${status.jobDeployed ? "ok" : ""}`}>
            {status.jobDeployed ? "Deployed" : "Not deployed"}
          </div>
          <div className="d">{last ? `last run ${runLabel(last.state, last.result)}` : "no runs yet"}</div>
        </div>
      </div>
      <div className="panel">
        <h3>Recent runs</h3>
        {status.lastRuns.length === 0 ? (
          <p className="cap">No runs to show.</p>
        ) : (
          <div className="tbl">
            <table>
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Started</th>
                  <th className="num">Duration</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {status.lastRuns.map((run) => (
                  <tr key={run.runId}>
                    <td>{run.runId}</td>
                    <td>{formatTime(run.startTime)}</td>
                    <td className="num">{formatDuration(run.startTime, run.endTime)}</td>
                    <td>
                      <span className={`chip ${chipClass(run.state, run.result)}`}>
                        {runLabel(run.state, run.result)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
