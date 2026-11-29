import { NoData, Problem } from "@/components/Notices";
import { RiskFilters } from "@/components/RiskFilters";
import { formatNumber } from "@/lib/format";
import { load } from "@/lib/server/problems";
import { getRisk } from "@/lib/server/queries";

export const dynamic = "force-dynamic";

type SearchParams = Record<string, string | string[] | undefined>;

function single(value: string | string[] | undefined): string | undefined {
  const first = Array.isArray(value) ? value[0] : value;
  return first === undefined || first === "" ? undefined : first;
}

const CHIP = { high: "hi", medium: "med", low: "ok" } as const;

export default async function RiskPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const filters = { store: single(params.store), item: single(params.item), level: single(params.level) };
  const result = await load(() => getRisk(filters));
  const rows = result.state === "ok" ? result.data : [];
  return (
    <>
      <div className="head">
        <h1>Stockout risk, next 7 days</h1>
        <RiskFilters {...filters} />
      </div>
      {result.state === "error" ? <Problem message={result.message} /> : null}
      {result.state === "empty" ? <NoData what="Stockout risk" /> : null}
      {result.state === "ok" && rows.length === 0 ? (
        <div className="notice" role="status">
          <strong>No rows match</strong>
          <span>Change or clear the filters.</span>
        </div>
      ) : null}
      {rows.length > 0 ? (
        <div className="panel">
          <p className="cap">
            Simulated stock and orders, as of {rows[0].as_of_date.slice(0, 10)}. {rows.length} rows, highest
            probability first. Low risk has no reason by design.
          </p>
          <div className="tbl">
            <table>
              <thead>
                <tr>
                  <th>Store</th>
                  <th>Item</th>
                  <th className="num">On hand</th>
                  <th className="num">Inbound 7d</th>
                  <th className="num">Forecast 7d</th>
                  <th className="num">Days of cover</th>
                  <th>Est. stockout</th>
                  <th className="num">p_stockout</th>
                  <th>Level</th>
                  <th>Why</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.store_id}/${row.item_id}`}>
                    <td>{row.store_id}</td>
                    <td>{row.item_id}</td>
                    <td className="num">{formatNumber(row.on_hand_units)}</td>
                    <td className="num">{formatNumber(row.inbound_units_7d)}</td>
                    <td className="num">{formatNumber(row.forecast_units_7d)}</td>
                    <td className="num">{formatNumber(row.days_of_cover, 1)}</td>
                    <td>{row.est_stockout_date ? row.est_stockout_date.slice(0, 10) : "—"}</td>
                    <td className="num">{formatNumber(row.p_stockout, 2)}</td>
                    <td>
                      <span className={`chip ${CHIP[row.risk_level] ?? "run"}`}>{row.risk_level}</span>
                    </td>
                    <td className="reason">{row.top_reason ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </>
  );
}
