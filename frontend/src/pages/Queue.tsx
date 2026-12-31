import { useCallback, useState } from "react";
import { api, type Page, query } from "../api";
import { BandTag, FlagTag, Problem, useLoad } from "../parts";
import { Link } from "../router";
import { showLocal } from "../time";
import { money, placeName, TRIGGER, words } from "../words";
import { Pager } from "./Transactions";

const PAGE = 25;

export function Queue() {
  const [filters, setFilters] = useState({ state: "open", trigger: "", username: "" });
  const [offset, setOffset] = useState(0);
  const load = useCallback(
    (signal: AbortSignal) =>
      api<Page>(`/analyst/flags${query({ ...filters, limit: PAGE, offset })}`, { signal }),
    [filters, offset],
  );
  const { data, error, loading, reload } = useLoad(load);

  function filter(changes: Partial<typeof filters>) {
    setFilters((old) => ({ ...old, ...changes }));
    setOffset(0);
  }

  return (
    <>
      <h1>Review queue</h1>
      <p>Charges flagged for fraud (60 or more) or bank risk (70 or more). Highest risk first.</p>
      <div className="filters" role="search">
        <select
          aria-label="State"
          value={filters.state}
          onChange={(e) => filter({ state: e.target.value })}
        >
          <option value="open">Open</option>
          <option value="cleared">Cleared</option>
          <option value="confirmed">Confirmed as fraud</option>
        </select>
        <select
          aria-label="Flagged for"
          value={filters.trigger}
          onChange={(e) => filter({ trigger: e.target.value })}
        >
          <option value="">Any reason</option>
          {Object.entries(TRIGGER).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
        <input
          type="search"
          aria-label="Cardholder username"
          placeholder="Cardholder username"
          value={filters.username}
          onChange={(e) => filter({ username: e.target.value.trim().toLowerCase() })}
          maxLength={20}
        />
      </div>
      <Problem error={error} retry={reload} />
      {!data && loading && <p role="status">Loading.</p>}
      {data && data.total === 0 && (
        <p className="empty">
          {filters.state === "open" && !filters.trigger && !filters.username
            ? "No open flags. Every flagged charge has been reviewed."
            : "No flagged charges match these filters."}
        </p>
      )}
      {data && data.total > 0 && (
        <>
          <table className="rows" aria-busy={loading}>
            <thead>
              <tr>
                <th>Charge</th>
                <th>Cardholder</th>
                <th>When and where</th>
                <th className="number">Bank risk</th>
                <th>Fraud score</th>
                <th>Flagged for</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((charge) => (
                <tr key={charge.id}>
                  <td>
                    <Link href={`/cases/${charge.flag!.id}`}>{charge.merchant_name}</Link>
                    <div className="hint">
                      {money(charge.total_amount, charge.currency)}, {words(charge.merchant_category)}
                    </div>
                  </td>
                  <td>{charge.username}</td>
                  <td>
                    {showLocal(charge.transaction_time)}
                    <div className="hint">{placeName(charge)}</div>
                  </td>
                  <td className="number" data-label="Bank risk">
                    <span className="small-score">{charge.assessment!.bank_risk!.score}</span>
                  </td>
                  <td data-label="Fraud score">
                    <span className="small-score">{charge.assessment!.fraud_score}</span>{" "}
                    <BandTag band={charge.assessment!.band} />
                  </td>
                  <td>
                    {TRIGGER[charge.flag!.trigger!]}{" "}
                    {charge.flag!.state !== "open" && <FlagTag charge={charge} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={offset} size={PAGE} total={data.total} onMove={setOffset} />
        </>
      )}
    </>
  );
}
