import { useState } from "react";
import { Link } from "react-router";
import type { InboxItem, Resolution, Run, Step } from "../api";
import { useGet, useSend, useTeam } from "../team";
import { Ago, Arguments, Field, Loaded, Page, Problem } from "../ui";

export function Inbox() {
  const inbox = useGet<InboxItem[]>("/inbox", 5_000);
  return (
    <Page title="Inbox" intro="Actions your agents will not take without you.">
      <Loaded query={inbox}>
        {(items) =>
          items.length ? (
            items.map(({ step, run }) => <Action key={step.id} step={step} run={run} />)
          ) : (
            <p className="empty">Nothing needs you right now.</p>
          )
        }
      </Loaded>
    </Page>
  );
}

function Action({ step, run }: { step: Step; run: Run }) {
  return (
    <article className="card">
      <p className="card-meta">
        {run.agent_name} · asked <Ago at={step.created_at} /> ·{" "}
        <Link to={`../runs/${run.id}`}>Open the run</Link>
      </p>
      <p className="quote">{run.input}</p>
      <Decide step={step} />
    </article>
  );
}

/** What a person can do about a step, here or in its run. */
export function Decide({ step }: { step: Step }) {
  const [note, setNote] = useState("");
  const decide = useSend<boolean>("POST", `/steps/${step.id}/decision`, (approve) => ({
    approve,
    note: note || null,
  }));
  const resolve = useSend<Resolution>("POST", `/steps/${step.id}/resolution`, (resolution) => ({
    resolution,
    note: note || null,
  }));
  const allowed = useTeam().can("approver");
  const busy = decide.isPending || resolve.isPending;
  const inDoubt = step.status === "unknown";

  return (
    <section aria-label={step.name}>
      <h2>
        {inDoubt ? "Did this happen? " : "Allow this? "}
        <code>{step.name}</code>
      </h2>
      <Arguments input={step.input} />
      {inDoubt && (
        <div className="evidence">
          <p>
            Stepwell started this action but never learned how it ended: <q>{step.error}</q>. Look
            in the system it changes, then say what you found.
          </p>
          <dl className="arguments">
            <div>
              <dt>Started</dt>
              <dd>{step.started_at && new Date(step.started_at).toLocaleString()}</dd>
            </div>
            <div>
              <dt>Idempotency key</dt>
              <dd>{step.id}</dd>
            </div>
          </dl>
        </div>
      )}
      {allowed ? (
        <>
          <Field
            label="Note (optional)"
            hint="Kept in the audit log. If you decline, the agent reads it."
          >
            {(p) => (
              <input
                {...p}
                value={note}
                maxLength={2000}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
          </Field>
          <Problem error={decide.error ?? resolve.error} />
          <div className="buttons">
            {inDoubt ? (
              <>
                <button type="button" disabled={busy} onClick={() => resolve.mutate("happened")}>
                  It happened
                </button>
                <button type="button" disabled={busy} onClick={() => resolve.mutate("retry")}>
                  It did not, do it again
                </button>
                <button type="button" disabled={busy} onClick={() => resolve.mutate("give_up")}>
                  It did not, skip it
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="primary"
                  disabled={busy}
                  onClick={() => decide.mutate(true)}
                >
                  Approve
                </button>
                <button type="button" disabled={busy} onClick={() => decide.mutate(false)}>
                  Decline
                </button>
              </>
            )}
          </div>
        </>
      ) : (
        <p>You can view this, but only approvers can decide.</p>
      )}
    </section>
  );
}
