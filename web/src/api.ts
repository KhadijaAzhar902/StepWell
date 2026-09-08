/** Talking to the Stepwell API. */

export type Role = "viewer" | "approver" | "admin";
export type RunStatus = "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled";
export type StepStatus =
  "awaiting_approval" | "ready" | "started" | "succeeded" | "failed" | "rejected" | "unknown";
export type Resolution = "happened" | "retry" | "give_up";

export interface Team {
  id: string;
  name: string;
  role: Role;
}

export interface Me {
  email: string;
  name: string;
  teams: Team[];
}

export interface Run {
  id: string;
  agent_name: string;
  status: RunStatus;
  input: string;
  output: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Block {
  type: string;
  text?: string;
}

export interface Step {
  id: string;
  run_id: string;
  seq: number;
  kind: "model" | "tool";
  status: StepStatus;
  name: string;
  input: Record<string, unknown> | null;
  output: { content?: string | Block[]; stop_reason?: string } | null;
  error: string | null;
  attempt: number;
  input_tokens: number;
  output_tokens: number;
  decided_by: string | null;
  decision_note: string | null;
  created_at: string;
  started_at: string | null;
  settled_at: string | null;
}

export interface RunDetail extends Run {
  steps: Step[];
}

export interface InboxItem {
  step: Step;
  run: Run;
}

export interface Agent {
  id: string;
  name: string;
  model: string;
  instructions: string;
  tools: { name: string; description: string; needs_approval: boolean; retry_safe: boolean }[];
  last_seen_at: string | null;
}

export interface Usage {
  tokens: number;
  limit: number | null;
  paused: boolean;
  days: {
    day: string;
    agent_name: string;
    runs: number;
    model_calls: number;
    tool_calls: number;
    input_tokens: number;
    output_tokens: number;
  }[];
}

export interface Member {
  id: string;
  name: string;
  email: string;
  role: Role;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
}

export interface Key {
  id: string;
  name: string;
  scope: "worker" | "manage";
  created_at: string;
}

export interface Settings {
  name: string;
  monthly_token_limit: number | null;
  retention_days: number | null;
  slack_connected: boolean;
}

export interface AuditEntry {
  id: string;
  actor: string;
  action: string;
  target: string;
  details: Record<string, unknown>;
  created_at: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function call<T>(
  method: string,
  path: string,
  { team, body }: { team?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-Stepwell": "1" };
  if (team) headers["Stepwell-Team"] = team;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/v1${path}`, { method, headers, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Stepwell cannot be reached. Check your connection and try again.");
  }
  if (!response.ok) throw new ApiError(response.status, await explain(response));
  return response.status === 204 ? (undefined as T) : response.json();
}

async function explain(response: Response): Promise<string> {
  const detail = (await response.json().catch(() => null))?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.at(-1) ?? "input"}: ${d.msg}`).join(". ");
  }
  return `Something went wrong (${response.status}). Try again in a moment.`;
}
