export interface Home {
  country: string;
  city: string;
  currency: string;
  time_zone: string;
}

export interface Me {
  username: string;
  role: "cardholder" | "analyst";
  display_name: string;
  home: Home | null;
}

export interface City {
  country: string;
  city: string;
  time_zone: string;
}

export interface Reference {
  categories: string[];
  entry_methods: string[];
  currencies: { code: string; decimal_places: number }[];
  cities: City[];
}

export type Band = "low" | "review" | "high";
export type FlagState = "open" | "cleared" | "confirmed";

export interface Tip {
  outcome: "no_tip" | "usual" | "likely_mistake" | "already_included" | "higher_than_usual";
  percent: number;
  usual_percent: number;
  usual_from_history: boolean;
  suggested_amount: string | null;
}

export interface Assessment {
  id: number;
  fraud_score: number;
  band: Band;
  confidence: "low" | "medium" | "high";
  tip: Tip;
  agent_status: "not_run" | "queued" | "done" | "fallback";
  /** Written by the agents for the cardholder. */
  explanation: string | null;
  reasons?: string[];
  /** Present only when the server allows this person to see it. */
  bank_risk?: { score: number; parts: Record<string, number> };
  /** The rest is for analysts. */
  signals?: { code: string; points: number }[];
  base_fraud_score?: number;
  agent_adjustment?: number;
  agent_run?: AgentRun | null;
  rules_version?: string;
}

export interface AgentRun {
  model: string;
  outcome: string;
  summary: string | null;
  /** What the agent asked for, before the limits. */
  proposed: number | null;
  steps: { tool: string; input: Record<string, string>; found: unknown }[];
  input_tokens: number;
  output_tokens: number;
  duration_ms: number;
}

export interface Charge {
  id: number;
  transaction_time: string;
  merchant_name: string;
  merchant_category: string;
  purchase_amount: string;
  tip_amount: string;
  total_amount: string;
  total_usd: string;
  service_charge_included: boolean;
  currency: string;
  country: string;
  city: string | null;
  entry_method: string;
  status: "posted" | "pending";
  assessment: Assessment | null;
  flag: { state: FlagState; flagged_at: string; id?: number; trigger?: Trigger } | null;
  username?: string;
}

export type Trigger = "fraud" | "risk" | "both";

export interface Page {
  total: number;
  items: Charge[];
}

export interface Upload {
  id: number;
  state: "preview" | "done";
  posted_rows: number;
  pending_rows: number;
  rejected_rows: number;
  added_rows?: number;
  already_present?: number;
  errors: { line: number; field: string; message: string }[];
}

export interface Case {
  charge: Charge;
  reviews: { decision: FlagState; note: string; at: string; reviewer: string }[];
  recent: Charge[];
}

/** status 0 means the server did not answer. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }

  get asleep() {
    return this.status === 0 || this.status >= 500;
  }
}

const NO_ANSWER = "The demo did not answer. Wait a moment and try again.";

async function toError(response: Response): Promise<ApiError> {
  if (response.status >= 500) return new ApiError(response.status, NO_ANSWER);
  const body = await response.json().catch(() => null);
  // While the demo sleeps, API Gateway answers "not found" itself. Our API always sends detail.
  if (response.status === 404 && !body?.detail) return new ApiError(0, NO_ANSWER);
  const detail = body?.detail;
  if (typeof detail === "string") return new ApiError(response.status, detail);
  const problems: { field: string; message: string }[] = [detail ?? []].flat();
  return new ApiError(
    response.status,
    "Check the marked fields.",
    Object.fromEntries(problems.map((p) => [p.field, p.message])),
  );
}

let onSignedOut = () => {};

/** Called when the server says the session has ended, except while signing in. */
export function whenSignedOut(callback: () => void) {
  onSignedOut = callback;
}

interface Options {
  method?: string;
  json?: unknown;
  body?: BodyInit;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const { json, headers, ...rest } = options;
  const hasBody = json !== undefined || rest.body !== undefined;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: hasBody ? "POST" : "GET",
      ...rest,
      ...(json !== undefined && { body: JSON.stringify(json) }),
      headers: { ...(json !== undefined && { "Content-Type": "application/json" }), ...headers },
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, NO_ANSWER);
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) onSignedOut();
    throw await toError(response);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export function query(values: Record<string, string | number | undefined>): string {
  const kept = Object.entries(values).filter(([, value]) => value !== undefined && value !== "");
  return kept.length ? `?${new URLSearchParams(kept.map(([k, v]) => [k, String(v)]))}` : "";
}
