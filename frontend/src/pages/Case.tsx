import { useCallback, useState } from "react";
import { type Assessment, api, type Case as CaseData, type FlagState } from "../api";
import {
  BandTag,
  ChargeFacts,
  Field,
  FlagTag,
  Problem,
  RiskParts,
  ScoreLine,
  TipResult,
  useAction,
  useLoad,
  usePolling,
} from "../parts";
import { Link } from "../router";
import { showLocal, showMoment } from "../time";
import { CONFIDENCE, FLAG, lookupWords, money, placeName, TRIGGER, words } from "../words";

export function Case({ id }: { id: number }) {
  const load = useCallback(
    (signal: AbortSignal) => api<CaseData>(`/analyst/flags/${id}`, { signal }),
    [id],
  );
  const { data, error, reload } = useLoad(load);
  const waiting = data?.charge.assessment?.agent_status === "queued";
  const gaveUp = usePolling(waiting, reload);
  const back = <Link href="/">Back to the queue</Link>;
  if (!data) {
    if (error?.status === 404) {
      return (
        <div className="narrow">
          <h1>There is no such case</h1>
          <p>{back}</p>
        </div>
      );
    }
    return error ? <Problem error={error} retry={reload} /> : <p role="status">Loading.</p>;
  }

  const { charge, reviews, recent } = data;
  const found = charge.assessment!;
  return (
    <>
      <p>{back}</p>
      <h1>
        {charge.merchant_name}, {money(charge.total_amount, charge.currency)}
      </h1>
      <p>
        {charge.username} <FlagTag charge={charge} /> Flagged for{" "}
        {TRIGGER[charge.flag!.trigger!].toLowerCase()} on {showMoment(charge.flag!.flagged_at)}.
      </p>
      <div className="case">
        <div>
          <div className="scores">
            <section className="card">
              <h2>Fraud score</h2>
              <ScoreLine
                label="Fraud score"
                score={found.fraud_score}
                marks={[30, 60]}
                band={found.band}
              />
              <p className="hint">{CONFIDENCE[found.confidence]}</p>
            </section>
            <section className="card">
              <h2>Bank risk</h2>
              <ScoreLine label="Bank risk" score={found.bank_risk!.score} marks={[70]} />
              <RiskParts parts={found.bank_risk!.parts} />
            </section>
          </div>
          <section>
            <h2>Signals</h2>
            <p className="hint">
              Worded as the cardholder sees them. Rules version {found.rules_version}.
            </p>
            <ol className="signals">
              {found.signals!.map((signal, i) => (
                <li key={signal.code}>
                  <span className="points">+{signal.points}</span>
                  <span>{found.reasons![i]}</span>
                  <span className="code">{signal.code}</span>
                </li>
              ))}
            </ol>
          </section>
          <AgentReview assessment={found} waiting={waiting && !gaveUp} />
          <TipResult charge={charge} assessment={found} />
          <section>
            <h2>Before this charge</h2>
            {recent.length === 0 ? (
              <p>No earlier purchases.</p>
            ) : (
              <table className="rows">
                <thead>
                  <tr>
                    <th>Merchant</th>
                    <th>When and where</th>
                    <th className="number">Total</th>
                    <th>Fraud score</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((past) => (
                    <tr key={past.id}>
                      <td>
                        {past.flag?.id ? (
                          <Link href={`/cases/${past.flag.id}`}>{past.merchant_name}</Link>
                        ) : (
                          past.merchant_name
                        )}
                        <div className="hint">{words(past.merchant_category)}</div>
                      </td>
                      <td>
                        {showLocal(past.transaction_time)}
                        <div className="hint">{placeName(past)}</div>
                      </td>
                      <td className="number">{money(past.total_amount, past.currency)}</td>
                      <td>
                        {past.assessment ? (
                          <>
                            <span className="small-score">{past.assessment.fraud_score}</span>{" "}
                            <BandTag band={past.assessment.band} /> <FlagTag charge={past} />
                          </>
                        ) : (
                          <span className="hint">History, not checked</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </div>
        <aside>
          <Decide id={id} state={charge.flag!.state} onDone={reload} />
          <section>
            <h2>The charge</h2>
            <ChargeFacts charge={charge} />
          </section>
          {reviews.length > 0 && (
            <section>
              <h2>Decisions</h2>
              <ol className="reviews">
                {reviews.map((review) => (
                  <li key={review.at}>
                    <strong>{FLAG[review.decision]}</strong> by {review.reviewer}
                    <div className="hint">{showMoment(review.at)}</div>
                    <p>{review.note}</p>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}

function AgentReview({ assessment, waiting }: { assessment: Assessment; waiting: boolean }) {
  const run = assessment.agent_run;
  const change = assessment.agent_adjustment ?? 0;
  const asked = run?.proposed ?? 0;
  const points = (n: number) => `${n > 0 ? "+" : ""}${n}`;
  return (
    <section>
      <h2>Agent review</h2>
      {!run && (
        <p role="status">
          {waiting ? "The agents are looking into this charge." : "The agents did not review this charge."}
        </p>
      )}
      {run && (
        <>
          <p>
            {run.summary ??
              `The review did not finish (${run.outcome}). This result comes from the rules alone.`}
          </p>
          {run.summary && (
            <p>
              <strong>
                {change
                  ? `Changed the fraud score by ${points(change)}, from ${assessment.base_fraud_score}.`
                  : "Left the fraud score as it was."}
              </strong>
              {asked !== change && ` It asked for ${points(asked)}, which the limits did not allow.`}
            </p>
          )}
          {run.steps.length > 0 && (
            <>
              <h3>What it looked up</h3>
              <ol className="steps">
                {run.steps.map((step, i) => (
                  <li key={i}>
                    <details>
                      <summary>{lookupWords(step)}</summary>
                      <pre>{JSON.stringify(step.found, null, 2)}</pre>
                    </details>
                  </li>
                ))}
              </ol>
            </>
          )}
          <p className="hint">
            {run.model}, {(run.duration_ms / 1000).toFixed(1)} seconds,{" "}
            {(run.input_tokens + run.output_tokens).toLocaleString("en-US")} tokens.
          </p>
        </>
      )}
    </section>
  );
}

function Decide(props: { id: number; state: FlagState; onDone: () => void }) {
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  const ready = note.trim().length >= 3;

  const decide = (decision: "cleared" | "confirmed") =>
    run(async () => {
      await api(`/analyst/flags/${props.id}/decision`, { json: { decision, note } });
      setNote("");
      props.onDone();
    });

  return (
    <section className="card">
      <h2>{props.state === "open" ? "Your decision" : "Change the decision"}</h2>
      <Field
        label="Note"
        hint="Needed for either choice. The cardholder never sees it."
        error={error?.fields.note}
      >
        {(field) => (
          <textarea
            {...field}
            rows={3}
            maxLength={1000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        )}
      </Field>
      <Problem error={error} />
      <div className="decisions">
        {props.state !== "cleared" && (
          <button type="button" disabled={busy || !ready} onClick={() => decide("cleared")}>
            Clear this charge
          </button>
        )}
        {props.state !== "confirmed" && (
          <button
            type="button"
            className="danger"
            disabled={busy || !ready}
            onClick={() => decide("confirmed")}
          >
            Confirm fraud
          </button>
        )}
      </div>
      <p className="hint">
        Clearing adds the charge to the person's normal history. Confirming keeps it out.
      </p>
    </section>
  );
}
