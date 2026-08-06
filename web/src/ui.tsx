/** Small pieces shared by the pages. */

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
