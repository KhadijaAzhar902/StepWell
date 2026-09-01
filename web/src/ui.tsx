/** Small pieces shared by the pages. */

import { type ReactNode, useId, useState } from "react";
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

/** A value shown once, such as a new key. */
export function Secret({ value, children }: { value: string; children: ReactNode }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="secret">
      <p>{children}</p>
      <div>
        <code>{value}</code>
        <button
          type="button"
          onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true))}
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </div>
  );
}

/** A tool's input, one line per argument. */
export function Arguments({ input }: { input: Record<string, unknown> | null }) {
  const entries = Object.entries(input ?? {});
  if (!entries.length) return null;
  return (
    <dl className="arguments">
      {entries.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Ago({ at }: { at: string }) {
  return (
    <time dateTime={at} title={new Date(at).toLocaleString()}>
      {ago(at)}
    </time>
  );
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
];
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function ago(at: string, now = Date.now()): string {
  const seconds = (now - new Date(at).getTime()) / 1000;
  const [unit, size] = UNITS.find(([, size]) => seconds >= size) ?? ["minute", 0];
  return size ? relative.format(-Math.floor(seconds / size), unit) : "just now";
}
