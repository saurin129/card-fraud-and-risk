import {
  type FormEvent,
  type ReactNode,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { ApiError, api, type Assessment, type Band, type Charge } from "./api";
import {
  BAND,
  BAND_MEANING,
  CONFIDENCE,
  entryWords,
  FLAG,
  money,
  placeName,
  RISK_PART,
  tipWords,
  words,
} from "./words";
import { showLocal } from "./time";

export const SIGNED_IN = "signed-in";

/** Load something, again whenever `load` changes or reload() is called. */
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const [turn, setTurn] = useState(0);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const request = new AbortController();
    setLoading(true);
    load(request.signal)
      .then((result) => {
        if (request.signal.aborted) return;
        setData(result);
        setError(undefined);
        setLoading(false);
      })
      .catch((problem) => {
        if (request.signal.aborted) return;
        setError(asApiError(problem));
        setLoading(false);
      });
    return () => request.abort();
  }, [load, turn]);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  // What failed because the session had ended is fetched again after signing back in.
  const signedOut = error?.status === 401;
  useEffect(() => {
    if (!signedOut) return;
    window.addEventListener(SIGNED_IN, reload);
    return () => window.removeEventListener(SIGNED_IN, reload);
  }, [signedOut, reload]);
  return { data, error, loading, reload };
}

function asApiError(problem: unknown): ApiError {
  if (problem instanceof ApiError) return problem;
  console.error(problem);
  return new ApiError(-1, "Something went wrong on this page. Reload it and try again.");
}

/** Run a form or button action once at a time and keep its error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const running = useRef(false);
  async function run(action: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (problem) {
      setError(asApiError(problem));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  const onSubmit = (action: () => Promise<void>) => (event: FormEvent) => {
    event.preventDefault();
    void run(action);
  };
  return { busy, error, run, onSubmit };
}

export function Problem({ error, retry }: { error?: ApiError; retry?: () => void }) {
  // The sign-in box is already open for an ended session.
  if (!error || error.status === 401) return null;
  return (
    <div className="problem" role="alert">
      <p>{error.message}</p>
      {retry && (
        <button type="button" className="quiet" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export interface FieldProps {
  id: string;
  "aria-invalid"?: true;
  "aria-describedby"?: string;
}

export function Field(props: {
  label: string;
  hint?: ReactNode;
  error?: string;
  children: (props: FieldProps) => ReactNode;
}) {
  const id = useId();
  const described = [props.hint && `${id}-hint`, props.error && `${id}-error`].filter(Boolean);
  return (
    <div className="field">
      <label htmlFor={id}>{props.label}</label>
      {props.children({
        id,
        "aria-invalid": props.error ? true : undefined,
        "aria-describedby": described.join(" ") || undefined,
      })}
      {props.hint && (
        <div className="hint" id={`${id}-hint`}>
          {props.hint}
        </div>
      )}
      {props.error && (
        <div className="field-error" id={`${id}-error`}>
          {props.error}
        </div>
      )}
    </div>
  );
}

/** Move the keyboard and screen reader to a heading when it appears or changes. */
export function useFocusOn(when: unknown): RefObject<HTMLHeadingElement | null> {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (when === undefined || when === null) return;
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView?.({ block: "nearest" });
  }, [when]);
  return heading;
}

const SHAPE: Record<Band, string> = { low: "●", review: "▲", high: "■" };

export function BandTag({ band }: { band: Band }) {
  return (
    <span className={`tag band-${band}`}>
      <span aria-hidden="true">{SHAPE[band]}</span> {BAND[band]}
    </span>
  );
}

export function FlagTag({ charge }: { charge: Charge }) {
  if (!charge.flag) return null;
  return <span className={`tag flag-${charge.flag.state}`}>{FLAG[charge.flag.state]}</span>;
}

/** A score on its 0 to 100 line, with the cutoffs marked. Points, never a percentage. */
export function ScoreLine(props: { label: string; score: number; marks: number[]; band?: Band }) {
  return (
    <div className="score">
      <div className="score-top">
        <span className="score-number">{props.score}</span>
        <span className="score-of">of 100 points</span>
        {props.band && <BandTag band={props.band} />}
      </div>
      <div
        className="line"
        role="img"
        aria-label={`${props.label}: ${props.score} of 100 points`}
      >
        <div className={`fill ${props.band ? `fill-${props.band}` : ""}`} style={{ width: `${props.score}%` }} />
        {props.marks.map((mark) => (
          <span key={mark} className="mark" style={{ left: `${mark}%` }}>
            {mark}
          </span>
        ))}
      </div>
    </div>
  );
}

export function TipResult({ charge, assessment }: { charge: Charge; assessment: Assessment }) {
  const tip = tipWords(assessment.tip, charge.currency);
  if (!tip) return null;
  const calm = assessment.tip.outcome === "usual";
  return (
    <section className={calm ? "note" : "note note-warn"}>
      <h3>{tip.title}</h3>
      <p>{tip.text}</p>
    </section>
  );
}

export function BankView({ risk }: { risk: NonNullable<Assessment["bank_risk"]> }) {
  return (
    <section className="bank" aria-labelledby="bank-view">
      <h3 id="bank-view">Bank view</h3>
      <p>How exposed the bank would be if it approved this charge. Flagged from 70.</p>
      <ScoreLine label="Bank risk" score={risk.score} marks={[70]} />
      <RiskParts parts={risk.parts} />
      <p className="hint">
        Demonstration only. These scores come from made-up data and simple rules, and they are not
        a bank decision. A real bank would keep its internal risk score private.
      </p>
    </section>
  );
}

export function RiskParts({ parts }: { parts: Record<string, number> }) {
  return (
    <dl className="sums">
      {Object.keys(RISK_PART).map((name) => (
        <div key={name}>
          <dt>{RISK_PART[name]}</dt>
          <dd>{parts[name] ?? 0}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ChargeFacts({ charge }: { charge: Charge }) {
  const facts: [string, ReactNode][] = [
    ["Purchase", money(charge.purchase_amount, charge.currency)],
    ["Tip", Number(charge.tip_amount) ? money(charge.tip_amount, charge.currency) : "None"],
    ["Total", money(charge.total_amount, charge.currency)],
    ["When", `${showLocal(charge.transaction_time)}, local time`],
    ["Where", placeName(charge)],
    ["Category", words(charge.merchant_category)],
    ["Card used by", entryWords(charge.entry_method)],
  ];
  if (charge.currency !== "USD") facts.splice(3, 0, ["In US dollars", money(charge.total_usd, "USD")]);
  if (charge.service_charge_included) facts.push(["Service charge", "Already in the bill"]);
  return (
    <dl className="facts">
      {facts.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const POLL_MS = 2_000;
const GIVE_UP_MS = 60_000;

/** Call `ask` every 2 seconds while `waiting`. True once a minute has passed. */
export function usePolling(waiting: boolean, ask: () => void): boolean {
  const [gaveUp, setGaveUp] = useState(false);
  useEffect(() => {
    if (!waiting || gaveUp) return;
    const timer = setInterval(ask, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, gaveUp, ask]);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setGaveUp(true), GIVE_UP_MS);
    return () => clearTimeout(timer);
  }, [waiting]);
  return gaveUp;
}

function ReviewState(props: { waiting: boolean; failed: boolean; from: number; to: number }) {
  return (
    <p className="hint" role="status">
      {props.waiting && "Reviewing details. The score may still change."}
      {props.failed && "Detailed review unavailable. This result comes from the rules alone."}
      {props.from !== props.to &&
        `The detailed review changed the score from ${props.from} to ${props.to}.`}
    </p>
  );
}

/** What a cardholder sees about one charge. It updates itself while the agents work. */
export function Result(props: { charge: Charge }) {
  const [charge, setCharge] = useState(props.charge);
  const first = props.charge.assessment;
  const id = first?.id;
  const waiting = charge.assessment?.agent_status === "queued";
  const ask = useCallback(() => {
    // A missed answer is fine, because the next one is two seconds away.
    api<Charge>(`/assessments/${id}`).then(setCharge, () => {});
  }, [id]);
  const gaveUp = usePolling(waiting, ask);
  const found = charge.assessment;
  if (!found) return <p>This charge is part of your history, so it was not checked.</p>;
  return (
    <div className="result">
      <ScoreLine label="Fraud score" score={found.fraud_score} marks={[30, 60]} band={found.band} />
      <ReviewState
        waiting={waiting && !gaveUp}
        failed={gaveUp || found.agent_status === "fallback"}
        from={first?.fraud_score ?? found.fraud_score}
        to={found.fraud_score}
      />
      <p className="verdict">{found.explanation ?? BAND_MEANING[found.band]}</p>
      {charge.flag && (
        <p>
          <FlagTag charge={charge} />{" "}
          {charge.flag.state === "open" && "A bank analyst will review this charge."}
          {charge.flag.state === "cleared" && "An analyst reviewed this charge and cleared it."}
          {charge.flag.state === "confirmed" && "An analyst reviewed this charge."}
        </p>
      )}
      {found.reasons && found.reasons.length > 0 ? (
        <>
          <h3>Why</h3>
          <ul className="reasons">
            {found.reasons.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </>
      ) : (
        <p>Nothing about this charge stands out.</p>
      )}
      <TipResult charge={charge} assessment={found} />
      <p className="hint">{CONFIDENCE[found.confidence]}</p>
      {found.bank_risk && <BankView risk={found.bank_risk} />}
    </div>
  );
}

export function Disclaimer() {
  return (
    <footer>
      <p>
        Fraud and risk demonstration. All people, charges and scores are made up. Never enter a real
        card number.
      </p>
      <p>
        City data from <a href="https://www.geonames.org">GeoNames</a>, CC BY 4.0.
      </p>
    </footer>
  );
}
