import type { Status } from "@/lib/server/rest";

type Props = { status: Status | null; problem: string | null };

function warehouseDot(state: string | null): string {
  if (state === "RUNNING") return "run";
  return state === null ? "off" : "idle";
}

/** Environment, identity, warehouse state and reachability, shown in the side menu on every page. */
export function ConnectionPanel({ status, problem }: Props) {
  return (
    <section className="conn" aria-label="Databricks connection">
      <span className="t">Databricks</span>
      {problem !== null || status === null ? (
        <p className="conn-problem">{problem ?? "Status unavailable"}</p>
      ) : (
        <>
          <div>
            <span>
              <span className={`dot ${status.workspaceReachable ? "ok" : "off"}`} />
              Workspace
            </span>
            <b>{status.workspaceReachable ? "reachable" : "unreachable"}</b>
          </div>
          <div>
            <span>Identity</span>
            <b>{status.identity ?? "—"}</b>
          </div>
          <div>
            <span>Environment</span>
            <b>{status.environment}</b>
          </div>
          <div>
            <span>
              <span className={`dot ${warehouseDot(status.warehouseState)}`} />
              Warehouse
            </span>
            <b>{status.warehouseState ?? "—"}</b>
          </div>
        </>
      )}
    </section>
  );
}
