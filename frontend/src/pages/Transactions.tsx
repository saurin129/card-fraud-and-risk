import { Fragment, useCallback, useId, useRef, useState } from "react";
import { api, type Charge, type Page, query, type Upload } from "../api";
import { BandTag, ChargeFacts, FlagTag, Problem, Result, useAction, useLoad } from "../parts";
import { showLocal } from "../time";
import { money, placeName, words } from "../words";

const PAGE = 25;
const NO_FILTERS = { search: "", band: "", status: "", flagged: "" };

export function Transactions() {
  const [filters, setFilters] = useState(NO_FILTERS);
  const [offset, setOffset] = useState(0);
  const load = useCallback(
    (signal: AbortSignal) =>
      api<Page>(`/transactions${query({ ...filters, limit: PAGE, offset })}`, { signal }),
    [filters, offset],
  );
  const { data, error, loading, reload } = useLoad(load);
  const filtered = Object.values(filters).some(Boolean);

  function filter(changes: Partial<typeof NO_FILTERS>) {
    setFilters((old) => ({ ...old, ...changes }));
    setOffset(0);
  }

  return (
    <>
      <h1>My transactions</h1>
      <UploadFile
        onAdded={() => {
          setFilters(NO_FILTERS);
          setOffset(0);
          reload();
        }}
      />
      <div className="filters" role="search">
        <input
          type="search"
          aria-label="Search merchants"
          placeholder="Search merchants"
          value={filters.search}
          onChange={(e) => filter({ search: e.target.value })}
          maxLength={100}
        />
        <select
          aria-label="Fraud band"
          value={filters.band}
          onChange={(e) => filter({ band: e.target.value })}
        >
          <option value="">Any fraud band</option>
          <option value="low">Low</option>
          <option value="review">Review</option>
          <option value="high">High</option>
        </select>
        <select
          aria-label="Status"
          value={filters.status}
          onChange={(e) => filter({ status: e.target.value })}
        >
          <option value="">Posted and pending</option>
          <option value="posted">Posted</option>
          <option value="pending">Pending</option>
        </select>
        <label className="tick">
          <input
            type="checkbox"
            checked={filters.flagged === "true"}
            onChange={(e) => filter({ flagged: e.target.checked ? "true" : "" })}
          />
          Flagged only
        </label>
        <a className="button quiet" href={`/api/transactions/export${query(filters)}`} download>
          Download {filtered ? "these" : "all"} as CSV
        </a>
      </div>
      <Problem error={error} retry={reload} />
      {!data && loading && <p role="status">Loading.</p>}
      {data && data.total === 0 && (
        <p className="empty">
          {filtered
            ? "No transactions match these filters."
            : "No transactions yet. Upload a CSV file above, or check a charge."}
        </p>
      )}
      {data && data.total > 0 && (
        <>
          <Table page={data} busy={loading} />
          <Pager offset={offset} size={PAGE} total={data.total} onMove={setOffset} />
        </>
      )}
    </>
  );
}

export function Pager(props: {
  offset: number;
  size: number;
  total: number;
  onMove: (offset: number) => void;
}) {
  const { offset, size, total, onMove } = props;
  return (
    <div className="pager">
      <span role="status">
        {offset + 1} to {Math.min(offset + size, total)} of {total.toLocaleString("en-US")}
      </span>
      <button
        type="button"
        className="quiet"
        disabled={offset === 0}
        onClick={() => onMove(Math.max(offset - size, 0))}
      >
        Previous
      </button>
      <button
        type="button"
        className="quiet"
        disabled={offset + size >= total}
        onClick={() => onMove(offset + size)}
      >
        Next
      </button>
    </div>
  );
}

function Table({ page, busy }: { page: Page; busy: boolean }) {
  const [open, setOpen] = useState<number>();
  const id = useId();
  return (
    <table className="rows" aria-busy={busy}>
      <thead>
        <tr>
          <th>Merchant</th>
          <th>When and where</th>
          <th className="number">Total</th>
          <th>Fraud score</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        {page.items.map((charge) => {
          const shown = open === charge.id;
          return (
            <Fragment key={charge.id}>
              <tr className={charge.flag?.state === "open" ? "flagged" : undefined}>
                <td>
                  <button
                    type="button"
                    className="link"
                    aria-expanded={shown}
                    aria-controls={shown ? `${id}-${charge.id}` : undefined}
                    onClick={() => setOpen(shown ? undefined : charge.id)}
                  >
                    {charge.merchant_name}
                  </button>
                  <div className="hint">{words(charge.merchant_category)}</div>
                </td>
                <td>
                  {showLocal(charge.transaction_time)}
                  <div className="hint">{placeName(charge)}</div>
                </td>
                <td className="number">
                  {money(charge.total_amount, charge.currency)}
                  {Number(charge.tip_amount) > 0 && (
                    <div className="hint">
                      with {money(charge.tip_amount, charge.currency)} tip
                    </div>
                  )}
                </td>
                <td>
                  {charge.assessment ? (
                    <>
                      <span className="small-score">{charge.assessment.fraud_score}</span>{" "}
                      <BandTag band={charge.assessment.band} />
                    </>
                  ) : (
                    <span className="hint">History, not checked</span>
                  )}
                </td>
                <td>
                  {words(charge.status)} <FlagTag charge={charge} />
                </td>
              </tr>
              {shown && (
                <tr className="details">
                  <td colSpan={5} id={`${id}-${charge.id}`}>
                    <Details charge={charge} />
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function Details({ charge }: { charge: Charge }) {
  const assessment = charge.assessment?.id;
  // The list leaves out the reasons, so fetch the full result when a row is opened.
  const load = useCallback(
    async (signal: AbortSignal) =>
      assessment ? api<Charge>(`/assessments/${assessment}`, { signal }) : charge,
    [assessment, charge],
  );
  const { data, error, reload } = useLoad(load);
  return (
    <div className="split">
      <ChargeFacts charge={charge} />
      {data ? <Result charge={data} /> : <Problem error={error} retry={reload} />}
    </div>
  );
}

function UploadFile({ onAdded }: { onAdded: () => void }) {
  const [upload, setUpload] = useState<Upload>();
  const input = useRef<HTMLInputElement>(null);
  const { busy, error, run } = useAction();

  const choose = (file: File) =>
    run(async () => {
      setUpload(undefined);
      try {
        setUpload(
          await api<Upload>("/imports", { body: file, headers: { "Content-Type": "text/csv" } }),
        );
      } finally {
        // So choosing the same file again, after fixing it, still counts as a change.
        if (input.current) input.current.value = "";
      }
    });

  const confirm = (id: number) =>
    run(async () => {
      setUpload(await api<Upload>(`/imports/${id}/confirm`, { method: "POST" }));
      onAdded();
    });

  const valid = upload ? upload.posted_rows + upload.pending_rows : 0;
  return (
    <section className="card upload" aria-labelledby="upload-title">
      <h2 id="upload-title">Add from a CSV file</h2>
      <p>
        Posted rows become your history. Pending rows are checked for fraud.{" "}
        <a href="/api/imports/sample" download>
          Download a sample file
        </a>{" "}
        to see the columns. Up to 5,000 rows, 50 of them pending.
      </p>
      <label className={`button ${busy ? "is-busy" : ""}`}>
        {busy ? "Working" : "Choose a CSV file"}
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          className="hidden-input"
          disabled={busy}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void choose(file);
          }}
        />
      </label>
      <Problem error={error} />
      <div role="status">
        {upload?.state === "preview" && (
          <div className="preview">
            <h3>Nothing is added yet</h3>
            <p>
              {count(upload.posted_rows, "posted row")}, {count(upload.pending_rows, "pending row")}{" "}
              and {count(upload.rejected_rows, "row")} with a problem.
            </p>
            {upload.errors.length > 0 && <Rejected upload={upload} />}
            {valid > 0 && (
              <button type="button" disabled={busy} onClick={() => confirm(upload.id)}>
                Add {count(valid, "row")}
              </button>
            )}
            <button type="button" className="quiet" onClick={() => setUpload(undefined)}>
              Cancel
            </button>
          </div>
        )}
        {upload?.state === "done" && (
          <p className="note">
            Added {count(upload.added_rows ?? 0, "row")}.
            {!!upload.already_present && ` You already had the other ${upload.already_present}.`}
          </p>
        )}
      </div>
    </section>
  );
}

function Rejected({ upload }: { upload: Upload }) {
  const shown = upload.errors.slice(0, 5);
  return (
    <>
      <ul className="rejected">
        {shown.map((e) => (
          <li key={`${e.line}-${e.field}`}>
            Line {e.line}, {words(e.field).toLowerCase()}: {e.message}
          </li>
        ))}
      </ul>
      <p>
        {upload.rejected_rows > shown.length && `And ${upload.rejected_rows - shown.length} more. `}
        <a href={`/api/imports/${upload.id}/errors`} download>
          Download the rejected rows with reasons
        </a>
      </p>
    </>
  );
}

const count = (n: number, noun: string) =>
  `${n.toLocaleString("en-US")} ${noun}${n === 1 ? "" : "s"}`;
