import { Link, useParams } from "react-router";
import type { RunDetail, Step } from "../api";
import { useGet, useSend, useTeam } from "../team";
import { Ago, Arguments, Loaded, Page, Problem, Status } from "../ui";
import { Decide } from "./inbox";

const FINAL = ["completed", "failed", "cancelled"];

export function Run() {
  const { run: id } = useParams();
  const run = useGet<RunDetail>(`/runs/${id}`, 2_000);
  const cancel = useSend("POST", `/runs/${id}/cancel`);
  const retry = useSend("POST", `/runs/${id}/retry`);
  const allowed = useTeam().can("approver");
  return (
    <Loaded query={run}>
      {(run) => (
        <Page
          title={`Run by ${run.agent_name}`}
          intro={
            <>
              <Status of={run.status} /> · started <Ago at={run.created_at} /> ·{" "}
              <Link to="../runs">All runs</Link>
            </>
          }
          action={
            allowed && (
              <div className="buttons">
                {run.status === "failed" && (
                  <button type="button" disabled={retry.isPending} onClick={() => retry.mutate()}>
                    Try again
                  </button>
                )}
                {!FINAL.includes(run.status) && (
                  <button type="button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
                    Cancel run
                  </button>
                )}
              </div>
            )
          }
        >
          <Problem error={cancel.error ?? retry.error} />
          <ol className="timeline">
            <li>
              <h2>Request</h2>
              <p className="prose">{run.input}</p>
            </li>
            {run.steps.map((step) => (
              <TimelineStep key={step.id} step={step} open={!FINAL.includes(run.status)} />
            ))}
            {run.error && (
              <li className="bad">
                <h2>The run stopped</h2>
                <p className="prose">{run.error}</p>
              </li>
            )}
          </ol>
        </Page>
      )}
    </Loaded>
  );
}

function TimelineStep({ step, open }: { step: Step; open: boolean }) {
  const needsPerson = step.status === "awaiting_approval" || step.status === "unknown";
  return (
    <li className={needsPerson && open ? "warn" : step.status === "failed" ? "bad" : ""}>
      {needsPerson && open ? (
        <Decide step={step} />
      ) : (
        <>
          <h2>
            {step.kind === "model" ? "Agent" : <code>{step.name}</code>} <Status of={step.status} />
          </h2>
          {step.kind === "tool" && <Arguments input={step.input} />}
          <Result text={said(step)} />
          {step.error && <p className="prose">{step.error}</p>}
        </>
      )}
      <p className="card-meta">{facts(step).join(" · ")}</p>
    </li>
  );
}

/** Tools often answer with a JSON object, which is easier to read as a list. */
function Result({ text }: { text: string }) {
  try {
    const value: unknown = JSON.parse(text);
    if (value && typeof value === "object" && !Array.isArray(value)) {
      return <Arguments input={value as Record<string, unknown>} />;
    }
  } catch {
    // Ordinary text.
  }
  return <p className="prose">{text}</p>;
}

function said(step: Step): string {
  const content = step.output?.content ?? "";
  if (typeof content === "string") return content;
  return content.map((block) => (block.type === "text" ? block.text : "")).join("");
}

function facts(step: Step): string[] {
  const facts: string[] = [];
  if (step.started_at && step.settled_at) {
    const ms = Date.parse(step.settled_at) - Date.parse(step.started_at);
    facts.push(ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
  }
  if (step.attempt > 1) facts.push(`attempt ${step.attempt}`);
  const tokens = step.input_tokens + step.output_tokens;
  if (tokens) facts.push(`${tokens.toLocaleString()} tokens`);
  if (step.decided_by) facts.push(`decided by ${step.decided_by}`);
  if (step.decision_note) facts.push(`“${step.decision_note}”`);
  return facts;
}
