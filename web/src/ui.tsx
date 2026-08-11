/** Small pieces shared by the pages. */

import { type ReactNode, useId } from "react";
import type { RunStatus, StepStatus } from "./api";

const LABELS: Record<RunStatus | StepStatus, [string, string]> = {
  queued: ["Queued", "quiet"],
  running: ["Running", "active"],
  waiting: ["Needs you", "warn"],
  completed: ["Completed", "good"],
  failed: ["Failed", "bad"],
  cancelled: ["Cancelled", "quiet"],
  awaiting_approval: ["Needs approval", "warn"],
  ready: ["Up next", "quiet"],
  started: ["Running", "active"],
  succeeded: ["Done", "good"],
  rejected: ["Declined", "quiet"],
  unknown: ["Needs checking", "warn"],
};
const MARKS: Record<string, string> = { quiet: "○", active: "◐", warn: "!", good: "✓", bad: "✕" };

export function Status({ of }: { of: RunStatus | StepStatus }) {
  const [label, tone] = LABELS[of];
  return (
    <span className={`status ${tone}`}>
      <span aria-hidden="true">{MARKS[tone]}</span> {label}
    </span>
  );
}

export function Page({
  title,
  intro,
  action,
  children,
}: {
  title: string;
  intro?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <title>{`${title} · Stepwell`}</title>
      <header className="page-head">
        <div>
          <h1>{title}</h1>
          {intro && <p>{intro}</p>}
        </div>
        {action}
      </header>
      {children}
    </>
  );
}

export function Problem({ error }: { error: Error | null }) {
  return error ? (
    <p className="problem" role="alert">
      {error.message}
    </p>
  ) : null;
}

/** Shows a request's result, or that it is loading or failed. */
export function Loaded<T>({
  query,
  children,
}: {
  query: { data?: T; error: Error | null };
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) {
    return (
      <>
        {query.error && <Problem error={query.error} />}
        {children(query.data)}
      </>
    );
  }
  return query.error ? <Problem error={query.error} /> : <p className="loading">Loading…</p>;
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}
