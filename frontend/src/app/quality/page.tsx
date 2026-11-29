import { NoData, Problem } from "@/components/Notices";
import { formatNumber, formatTime } from "@/lib/format";
import { load } from "@/lib/server/problems";
import { getQuality } from "@/lib/server/queries";

export const dynamic = "force-dynamic";

export default async function QualityPage() {
  const result = await load(getQuality);
  if (result.state === "error") {
    return (
      <>
        <h1>Pipeline quality</h1>
        <Problem message={result.message} />
      </>
    );
  }
  if (result.state === "empty" || result.data.runs.length === 0) {
    return (
      <>
        <h1>Pipeline quality</h1>
        <NoData what="Pipeline quality" />
      </>
    );
  }
  const { dqResults, quarantine, reconciliation, runs, runId } = result.data;
  const passed = dqResults.filter((rule) => rule.passed).length;
  const quarantined = quarantine.reduce((sum, row) => sum + row.rows_quarantined, 0);
  const allMatch = reconciliation.length > 0 && reconciliation.every((check) => check.matches);
  return (
    <>
      <h1>
        Pipeline quality <span className="reason">run {runId}</span>
      </h1>
      <div className="tiles">
        <div className="tile">
          <div className="l">Rules passed</div>
          <div className={`v ${passed === dqResults.length ? "ok" : "hi"}`}>
            {passed} / {dqResults.length}
          </div>
          <div className="d">last run</div>
        </div>
        <div className="tile">
          <div className="l">Quarantined rows</div>
          <div className="v">{formatNumber(quarantined)}</div>
          <div className="d">failed a rule, kept aside</div>
        </div>
        <div className="tile">
          <div className="l">Reconciliation</div>
          <div className={`v small ${allMatch ? "ok" : "hi"}`}>
            {reconciliation.length === 0 ? "No checks" : allMatch ? "Matches" : "Differs"}
          </div>
          <div className="d">legacy extract vs Delta</div>
        </div>
      </div>
      <div className="panel">
        <h3>Rule results</h3>
        <div className="tbl">
          <table>
            <thead>
              <tr>
                <th>Table</th>
                <th>Rule</th>
                <th className="num">Rows checked</th>
                <th className="num">Failed</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {dqResults.map((rule) => (
                <tr key={`${rule.table_name}/${rule.rule_name}`}>
                  <td>
                    <code>{rule.table_name}</code>
                  </td>
                  <td>{rule.rule_name}</td>
                  <td className="num">{formatNumber(rule.rows_checked)}</td>
                  <td className="num">{formatNumber(rule.rows_failed)}</td>
                  <td>
                    <span className={`chip ${rule.passed ? "ok" : "hi"}`}>{rule.passed ? "pass" : "fail"}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="panel">
        <h3>Quarantine</h3>
        {quarantine.length === 0 ? (
          <p className="cap">No rows quarantined in this run.</p>
        ) : (
          <div className="tbl">
            <table>
              <thead>
                <tr>
                  <th>Source table</th>
                  <th>Rule</th>
                  <th className="num">Rows</th>
                </tr>
              </thead>
              <tbody>
                {quarantine.map((row) => (
                  <tr key={`${row.source_table}/${row.rule_name}`}>
                    <td>
                      <code>{row.source_table}</code>
                    </td>
                    <td>{row.rule_name}</td>
                    <td className="num">{formatNumber(row.rows_quarantined)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="panel">
        <h3>Reconciliation: legacy extract vs Delta</h3>
        {reconciliation.length === 0 ? (
          <p className="cap">No reconciliation checks in this run.</p>
        ) : (
          <div className="tbl">
            <table>
              <thead>
                <tr>
                  <th>Check</th>
                  <th className="num">Legacy</th>
                  <th className="num">Delta</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {reconciliation.map((check) => (
                  <tr key={check.check_name}>
                    <td>{check.check_name}</td>
                    <td className="num">{formatNumber(check.legacy_value)}</td>
                    <td className="num">{formatNumber(check.lakehouse_value)}</td>
                    <td>
                      <span className={`chip ${check.matches ? "ok" : "hi"}`}>{check.matches ? "match" : "differs"}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="panel">
        <h3>Last 10 pipeline runs</h3>
        <div className="tbl">
          <table>
            <thead>
              <tr>
                <th>Started</th>
                <th>Task</th>
                <th>Run</th>
                <th className="num">Rows in</th>
                <th className="num">Rows out</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={`${run.run_id}/${run.task_name}/${run.started_ts}`}>
                  <td>{formatTime(run.started_ts)}</td>
                  <td>
                    <code>{run.task_name}</code>
                  </td>
                  <td className="reason">{run.run_id}</td>
                  <td className="num">{formatNumber(run.rows_in)}</td>
                  <td className="num">{formatNumber(run.rows_out)}</td>
                  <td>
                    <span className={`chip ${run.status.toLowerCase() === "success" ? "ok" : "hi"}`}>{run.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
