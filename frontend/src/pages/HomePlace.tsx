import { useState } from "react";
import { api, type Reference } from "../api";
import { Field, Problem, useAction } from "../parts";
import { PlaceFields } from "./PlaceFields";

/** Asked once, after the first sign-in. */
export function HomePlace(props: { reference: Reference; onSaved: () => Promise<void> }) {
  const [place, setPlace] = useState({ country: "US", city: "" });
  const [currency, setCurrency] = useState("USD");
  const { busy, error, onSubmit } = useAction();
  return (
    <div className="narrow">
      <h1>Where do you live?</h1>
      <p>Charges far from home are one of the things the demo checks. A made-up answer is fine.</p>
      <form
        className="card"
        onSubmit={onSubmit(async () => {
          await api("/me/home", { method: "PUT", json: { ...place, currency } });
          await props.onSaved();
        })}
      >
        <PlaceFields
          cities={props.reference.cities}
          {...place}
          onChange={(country, city) => setPlace({ country, city })}
        />
        <Field label="Currency you usually pay in">
          {(field) => (
            <select {...field} value={currency} onChange={(e) => setCurrency(e.target.value)}>
              {props.reference.currencies.map(({ code }) => (
                <option key={code}>{code}</option>
              ))}
            </select>
          )}
        </Field>
        <Problem error={error} />
        <button disabled={busy}>{busy ? "Saving" : "Save and continue"}</button>
      </form>
    </div>
  );
}
