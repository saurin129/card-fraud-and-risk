import type { Assessment, Band, FlagState, Tip, Trigger } from "./api";

export function words(name: string): string {
  const text = name.replaceAll("_", " ");
  return text[0].toUpperCase() + text.slice(1);
}

const ENTRY: Record<string, string> = {
  chip: "Chip",
  contactless: "Contactless",
  swipe: "Swipe",
  keyed: "Number typed in",
  online: "Online",
};
export const entryWords = (method: string) => ENTRY[method] ?? words(method);

export const BAND: Record<Band, string> = { low: "Low", review: "Review", high: "High" };

export const BAND_MEANING: Record<Band, string> = {
  low: "This looks like your normal spending.",
  review: "Some of this is unusual for you. Make sure you recognize it.",
  high: "This is very unlike your normal spending. If you did not make it, contact your bank.",
};

export const FLAG: Record<FlagState, string> = {
  open: "Flagged",
  cleared: "Cleared",
  confirmed: "Confirmed as fraud",
};

export const TRIGGER: Record<Trigger, string> = {
  fraud: "Fraud score",
  risk: "Bank risk",
  both: "Fraud and bank risk",
};

export const RISK_PART: Record<string, string> = {
  fraud: "60% of the fraud score",
  exposure: "Size of the charge",
  entry_method: "How the card was used",
  prior_flags: "Flags in the last 90 days",
};

const LOOKUP: Record<string, string> = {
  get_spending_baseline: "Usual spending",
  get_recent_transactions: "Recent purchases",
  get_merchant_history: "Past purchases at this merchant",
  get_location_history: "Places and trips",
  get_tip_history: "Past tips",
  get_prior_flags: "Earlier flags",
};
export function lookupWords(step: { tool: string; input: Record<string, string> }): string {
  const name = LOOKUP[step.tool] ?? words(step.tool);
  return step.input.category ? `${name}: ${words(step.input.category).toLowerCase()}` : name;
}

export const CONFIDENCE: Record<Assessment["confidence"], string> = {
  low: "Low confidence: fewer than 10 past purchases to compare with.",
  medium: "Medium confidence: 10 to 49 past purchases to compare with.",
  high: "High confidence: 50 or more past purchases to compare with.",
};

export function money(amount: string, currency: string): string {
  const digits = amount.split(".")[1]?.length ?? 0;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(amount));
}

const countries = new Intl.DisplayNames("en", { type: "region" });
export const countryName = (code: string) => countries.of(code) ?? code;

export function placeName(charge: { city: string | null; country: string }): string {
  return charge.city
    ? `${charge.city}, ${countryName(charge.country)}`
    : `Online, ${countryName(charge.country)}`;
}

/** A title and a sentence. Null when there is no tip to talk about. */
export function tipWords(tip: Tip, currency: string): { title: string; text: string } | null {
  const usual = tip.usual_from_history
    ? `You usually tip about ${tip.usual_percent}% here.`
    : `You have few past tips to compare with, so this uses a typical ${tip.usual_percent}%.`;
  switch (tip.outcome) {
    case "no_tip":
      return null;
    case "usual":
      return { title: "Tip looks normal", text: `This tip is ${tip.percent}%.` };
    case "higher_than_usual":
      return { title: "Tip is higher than usual", text: `This tip is ${tip.percent}%. ${usual}` };
    case "already_included":
      return {
        title: "You may be tipping twice",
        text: `The bill already includes a service charge, and this adds ${tip.percent}%.`,
      };
    case "likely_mistake":
      return {
        title: "This tip looks like a mistake",
        text:
          `It is ${tip.percent}% of the purchase. ${usual}` +
          (tip.suggested_amount ? ` That would be ${money(tip.suggested_amount, currency)}.` : ""),
      };
  }
}
