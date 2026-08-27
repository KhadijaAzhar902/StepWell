import { useState } from "react";
import type { Usage } from "../api";
import { useGet } from "../team";
import { Loaded, Page } from "../ui";

type Row = Usage["days"][number];

export function UsagePage() {
  const usage = useGet<Usage>("/usage", 30_000);
  return (
    <Page title="Usage" intro="This calendar month, in UTC.">
      <Loaded query={usage}>
        {(usage) => (
          <>
            <Total usage={usage} />
            <Daily days={usage.days} />
            <ByAgent days={usage.days} />
          </>
        )}
      </Loaded>
    </Page>
  );
}

function Total({ usage }: { usage: Usage }) {
  return (
    <section className="card">
      <p className="figure">{usage.tokens.toLocaleString()}</p>
      <p>
        tokens used{" "}
        {usage.limit === null
          ? "(no monthly limit)"
          : `of the ${usage.limit.toLocaleString()} allowed each month`}
      </p>
      {usage.limit !== null && (
        <meter aria-label="Share of the limit used" max={usage.limit || 1} value={usage.tokens} />
      )}
    </section>
  );
}

const tokens = (row: Row) => row.input_tokens + row.output_tokens;
const compact = new Intl.NumberFormat("en", { notation: "compact" });

/** The smallest round number that is not below the value. */
export function roundUp(value: number): number {
  const size = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return ([1, 2, 5, 10].find((step) => step * size >= value) ?? 10) * size;
}

function Daily({ days }: { days: Row[] }) {
  const [shown, setShown] = useState<number>();
  if (!days.length) return <p className="empty">No agent has run this month.</p>;
  const now = new Date();
  const totals = Array.from({ length: now.getUTCDate() }, (_, i) =>
    days
      .filter((row) => Number(row.day.slice(-2)) === i + 1)
      .reduce((sum, row) => sum + tokens(row), 0),
  );
  const top = roundUp(Math.max(...totals));
  const month = now.toLocaleString("en", { month: "long", timeZone: "UTC" });
  return (
    <figure className="card">
      <figcaption>
        <h2>Tokens per day</h2>
        <output>
          {shown === undefined
            ? "Point at a day to see its total."
            : `${shown + 1} ${month}: ${totals[shown]?.toLocaleString()} tokens`}
        </output>
      </figcaption>
      <div className="chart">
        <div className="scale" aria-hidden="true">
          {[top, top / 2, 0].map((tick) => (
            <span key={tick}>{compact.format(tick)}</span>
          ))}
        </div>
        <ol onMouseLeave={() => setShown(undefined)}>
          {totals.map((total, i) => (
            <li key={i}>
              <button
                type="button"
                aria-label={`${i + 1} ${month}: ${total.toLocaleString()} tokens`}
                onMouseEnter={() => setShown(i)}
                onFocus={() => setShown(i)}
              >
                <span style={{ height: `${(total / top) * 100}%` }} />
              </button>
              <small aria-hidden="true">{i % 5 === 0 ? i + 1 : ""}</small>
            </li>
          ))}
        </ol>
      </div>
    </figure>
  );
}

function ByAgent({ days }: { days: Row[] }) {
  const agents = Object.entries(Object.groupBy(days, (row) => row.agent_name));
  if (!agents.length) return null;
  const sum = (rows: Row[], of: (row: Row) => number) =>
    rows.reduce((total, row) => total + of(row), 0).toLocaleString();
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Agent</th>
            <th className="number">Runs</th>
            <th className="number">Model calls</th>
            <th className="number">Tool calls</th>
            <th className="number">Input tokens</th>
            <th className="number">Output tokens</th>
          </tr>
        </thead>
        <tbody>
          {agents.map(([name, rows = []]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className="number">{sum(rows, (r) => r.runs)}</td>
              <td className="number">{sum(rows, (r) => r.model_calls)}</td>
              <td className="number">{sum(rows, (r) => r.tool_calls)}</td>
              <td className="number">{sum(rows, (r) => r.input_tokens)}</td>
              <td className="number">{sum(rows, (r) => r.output_tokens)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
