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
