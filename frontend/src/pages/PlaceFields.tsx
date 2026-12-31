import { useMemo } from "react";
import type { City } from "../api";
import { Field } from "../parts";
import { countryName } from "../words";

export function PlaceFields(props: {
  cities: City[];
  country: string;
  city: string;
  onChange: (country: string, city: string) => void;
  cityOptional?: boolean;
  countryLabel?: string;
  errors?: Record<string, string>;
}) {
  const countries = useMemo(
    () =>
      [...new Set(props.cities.map((c) => c.country))]
        .map((code) => ({ code, name: countryName(code) }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [props.cities],
  );
  const cities = useMemo(
    () => props.cities.filter((c) => c.country === props.country).map((c) => c.city).sort(),
    [props.cities, props.country],
  );
  return (
    <div className="pair">
      <Field label={props.countryLabel ?? "Country"} error={props.errors?.country}>
        {(field) => (
          <select
            {...field}
            value={props.country}
            onChange={(e) => props.onChange(e.target.value, "")}
            required
          >
            <option value="">Choose</option>
            {countries.map(({ code, name }) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field
        label={props.cityOptional ? "City (optional)" : "City"}
        hint="Larger cities only. Choose the nearest."
        error={props.errors?.city}
      >
        {(field) => (
          <select
            {...field}
            value={props.city}
            onChange={(e) => props.onChange(props.country, e.target.value)}
            required={!props.cityOptional}
            disabled={!props.country}
          >
            <option value="">{props.cityOptional ? "None" : "Choose"}</option>
            {cities.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        )}
      </Field>
    </div>
  );
}
