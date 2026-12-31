import { useEffect, useRef, useState } from "react";
import { api, type Charge, type Home, type Page, type Reference, type Tip } from "../api";
import { Field, Problem, Result, useAction, useFocusOn, useLoad } from "../parts";
import { Link } from "../router";
import { showLocal, wallTimeNow, zonedTime } from "../time";
import { entryWords, money, tipWords, words } from "../words";
import { PlaceFields } from "./PlaceFields";

interface Form {
  merchant: string;
  category: string;
  amount: string;
  currency: string;
  /** Empty means now. */
  when: string;
  country: string;
  city: string;
  entry: string;
  tipping: boolean;
  tip: string;
  tipIn: "amount" | "percent";
  service: boolean;
}

const emptyForm = (home: Home): Form => ({
  merchant: "",
  category: "",
  amount: "",
  currency: home.currency,
  when: "",
  country: home.country,
  city: home.city,
  entry: "chip",
  tipping: false,
  tip: "",
  tipIn: "percent",
  service: false,
});

const isAmount = (text: string) => /^\d+(\.\d+)?$/.test(text);

/** The tip as an amount, or null while it cannot be worked out. */
function tipAmount(form: Form, places: number): string | null {
  if (!form.tipping || form.tip === "") return "0";
  if (!isAmount(form.tip)) return null;
  if (form.tipIn === "amount") return form.tip;
  if (!isAmount(form.amount)) return null;
  return ((Number(form.amount) * Number(form.tip)) / 100).toFixed(places);
}

const loadCount = (signal: AbortSignal) => api<Page>("/transactions?limit=1", { signal });

export function CheckCharge({ home, reference }: { home: Home; reference: Reference }) {
  const [form, setForm] = useState(() => emptyForm(home));
  const [charge, setCharge] = useState<Charge>();
  const { busy, error, onSubmit } = useAction();
  const history = useLoad(loadCount);
  const resultHeading = useFocusOn(charge?.id);

  // The same key goes with every try of the same charge, so a double click or a lost
  // answer never saves it twice. Any change to the form makes it a new charge.
  const attempt = useRef<{ key: string; time: string }>(null);
  function change(changes: Partial<Form>) {
    attempt.current = null;
    setForm((old) => ({ ...old, ...changes }));
  }

  const online = form.entry === "online";
  const place = reference.cities.find((c) => c.country === form.country && c.city === form.city);
  const zone = place?.time_zone ?? home.time_zone;
  const places = reference.currencies.find((c) => c.code === form.currency)?.decimal_places ?? 2;
  const tip = tipAmount(form, places);
  const total =
    isAmount(form.amount) && tip !== null
      ? (Number(form.amount) + Number(tip)).toFixed(places)
      : null;

  async function send() {
    attempt.current ??= {
      key: crypto.randomUUID(),
      time: zonedTime(form.when || wallTimeNow(zone), zone),
    };
    const saved = await api<Charge>("/charges", {
      headers: { "Idempotency-Key": attempt.current.key },
      json: {
        transaction_time: attempt.current.time,
        merchant_name: form.merchant,
        merchant_category: form.category,
        purchase_amount: form.amount,
        tip_amount: tip ?? form.tip,
        service_charge_included: form.tipping && form.service,
        currency: form.currency,
        country: form.country,
        city: form.city,
        entry_method: form.entry,
      },
    });
    setCharge(saved);
  }

  return (
    <div className="check">
      <section aria-labelledby="check-title">
        <h1 id="check-title">Check a charge</h1>
        {history.data?.total === 0 && (
          <div className="note">
            <p>
              You have no past purchases yet, so there is little to compare with and results have low
              confidence. <Link href="/transactions">Upload your history</Link> first, or try the
              sample file there.
            </p>
          </div>
        )}
        <form className="card" onSubmit={onSubmit(send)}>
          <Field label="Merchant" error={error?.fields.merchant_name}>
            {(field) => (
              <input
                {...field}
                value={form.merchant}
                onChange={(e) => change({ merchant: e.target.value })}
                maxLength={100}
                autoComplete="off"
                required
              />
            )}
          </Field>
          <div className="pair">
            <Field label="Category" error={error?.fields.merchant_category}>
              {(field) => (
                <select
                  {...field}
                  value={form.category}
                  onChange={(e) => change({ category: e.target.value })}
                  required
                >
                  <option value="">Choose</option>
                  {reference.categories.map((name) => (
                    <option key={name} value={name}>
                      {words(name)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="How the card was used" error={error?.fields.entry_method}>
              {(field) => (
                <select
                  {...field}
                  value={form.entry}
                  onChange={(e) => change({ entry: e.target.value })}
                >
                  {reference.entry_methods.map((name) => (
                    <option key={name} value={name}>
                      {entryWords(name)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
          <div className="pair">
            <Field
              label={form.tipping ? "Purchase, before tip" : "Purchase"}
              error={error?.fields.purchase_amount}
            >
              {(field) => (
                <input
                  {...field}
                  value={form.amount}
                  onChange={(e) => change({ amount: e.target.value.trim() })}
                  inputMode="decimal"
                  autoComplete="off"
                  required
                />
              )}
            </Field>
            <Field label="Currency" error={error?.fields.currency}>
              {(field) => (
                <select
                  {...field}
                  value={form.currency}
                  onChange={(e) => change({ currency: e.target.value })}
                >
                  {reference.currencies.map(({ code }) => (
                    <option key={code}>{code}</option>
                  ))}
                </select>
              )}
            </Field>
          </div>

          <label className="tick">
            <input
              type="checkbox"
              checked={form.tipping}
              onChange={(e) => change({ tipping: e.target.checked })}
            />
            Add a tip
          </label>
          {form.tipping && (
            <TipFields
              form={form}
              change={change}
              tip={tip}
              error={error?.fields.tip_amount}
            />
          )}
          {total && (
            <p className="total">
              Total <strong>{money(total, form.currency)}</strong>
            </p>
          )}

          <PlaceFields
            cities={reference.cities}
            country={form.country}
            city={form.city}
            onChange={(country, city) => change({ country, city })}
            cityOptional={online}
            countryLabel={online ? "Merchant's country" : "Country"}
            errors={error?.fields}
          />
          <Field
            label="Date and time"
            hint={
              form.when ? (
                <button type="button" className="link" onClick={() => change({ when: "" })}>
                  Use the time now
                </button>
              ) : (
                `Now, on the clock in ${place?.city ?? home.city}. Change it if the charge was earlier.`
              )
            }
            error={error?.fields.transaction_time}
          >
            {(field) => (
              <input
                {...field}
                type="datetime-local"
                value={form.when || wallTimeNow(zone)}
                onChange={(e) => change({ when: e.target.value })}
                required
              />
            )}
          </Field>
          <Problem error={error} />
          <button disabled={busy}>{busy ? "Checking" : "Check this charge"}</button>
        </form>
      </section>

      <section className="outcome" aria-labelledby="result-title">
        {charge ? (
          <>
            <h2 id="result-title" ref={resultHeading} tabIndex={-1}>
              {charge.merchant_name}, {money(charge.total_amount, charge.currency)}
            </h2>
            <p className="hint">{showLocal(charge.transaction_time)}</p>
            <Result key={charge.id} charge={charge} />
            <button
              type="button"
              className="quiet"
              onClick={() => {
                attempt.current = null;
                setForm(emptyForm(home));
                setCharge(undefined);
              }}
            >
              Check another charge
            </button>
          </>
        ) : (
          <>
            <h2 id="result-title">What you will see</h2>
            <p>
              A fraud score from 0 to 100, with the reasons in plain words. It says how unlike your
              past spending the charge is, not how likely fraud is.
            </p>
            <dl className="legend">
              <div>
                <dt className="band-low">● Low, 0 to 29</dt>
                <dd>Normal for you.</dd>
              </div>
              <div>
                <dt className="band-review">▲ Review, 30 to 59</dt>
                <dd>Partly unusual. Worth a look.</dd>
              </div>
              <div>
                <dt className="band-high">■ High, 60 to 100</dt>
                <dd>Flagged for a bank analyst.</dd>
              </div>
            </dl>
          </>
        )}
      </section>
    </div>
  );
}

function TipFields(props: {
  form: Form;
  change: (changes: Partial<Form>) => void;
  tip: string | null;
  error?: string;
}) {
  const { form, change, tip } = props;
  const checked = useTipCheck(form, tip);
  const warning = checked && checked.outcome !== "usual" && tipWords(checked, form.currency);
  const suggested = checked?.suggested_amount;
  return (
    <fieldset>
      <legend>Tip</legend>
      <div className="tip-row">
        <Field
          label={form.tipIn === "percent" ? "Tip in percent" : "Tip amount"}
          hint={
            form.tipIn === "percent" && tip !== null && Number(tip) > 0
              ? `That is ${money(tip, form.currency)}.`
              : undefined
          }
          error={props.error}
        >
          {(field) => (
            <input
              {...field}
              value={form.tip}
              onChange={(e) => change({ tip: e.target.value.trim() })}
              inputMode="decimal"
              autoComplete="off"
            />
          )}
        </Field>
        <div className="switch" role="radiogroup" aria-label="Enter the tip as">
          {(["percent", "amount"] as const).map((unit) => (
            <label key={unit}>
              <input
                type="radio"
                name="tip-unit"
                checked={form.tipIn === unit}
                // Keep the same tip when the unit changes, if it can be worked out.
                onChange={() => change({ tipIn: unit, tip: converted(form, tip, unit) })}
              />
              {unit === "percent" ? "%" : form.currency}
            </label>
          ))}
        </div>
      </div>
      <label className="tick">
        <input
          type="checkbox"
          checked={form.service}
          onChange={(e) => change({ service: e.target.checked })}
        />
        The bill already includes a service charge
      </label>
      <div role="status">
        {warning && (
          <div className="note note-warn">
            <h3>{warning.title}</h3>
            <p>{warning.text}</p>
            {suggested && (
              <button
                type="button"
                className="quiet"
                onClick={() => change({ tipIn: "amount", tip: suggested })}
              >
                Change the tip to {money(suggested, form.currency)}
              </button>
            )}
          </div>
        )}
      </div>
    </fieldset>
  );
}

function converted(form: Form, tip: string | null, unit: Form["tipIn"]): string {
  if (!form.tip || tip === null) return form.tip;
  if (unit === "amount") return tip;
  const purchase = Number(form.amount);
  return purchase ? String(Math.round((Number(tip) / purchase) * 10_000) / 100) : "";
}

/** Ask the server about the tip after a pause in typing, before the charge is sent. */
function useTipCheck(form: Form, tip: string | null): Tip | undefined {
  const [answer, setAnswer] = useState<{ asked: string; tip: Tip }>();
  const ready =
    form.category && isAmount(form.amount) && Number(form.amount) > 0 && tip && Number(tip) > 0;
  const question = ready
    ? JSON.stringify({
        merchant_category: form.category,
        purchase_amount: form.amount,
        tip_amount: tip,
        service_charge_included: form.service,
        currency: form.currency,
      })
    : "";
  useEffect(() => {
    if (!question) return;
    const request = new AbortController();
    const timer = setTimeout(() => {
      api<Tip>("/tips/check", { json: JSON.parse(question), signal: request.signal })
        .then((found) => setAnswer({ asked: question, tip: found }))
        // Only a hint. The full check covers the tip as well.
        .catch(() => {});
    }, 400);
    return () => {
      clearTimeout(timer);
      request.abort();
    };
  }, [question]);
  return question && answer?.asked === question ? answer.tip : undefined;
}
