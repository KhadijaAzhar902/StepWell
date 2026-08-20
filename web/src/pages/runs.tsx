import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { type Agent, call, type Run } from "../api";
import { useGet, useSend, useTeam } from "../team";
import { Ago, Field, Loaded, Page, Problem, Status } from "../ui";
import { fields } from "./auth";

const PAGE = 50;
const STATUSES = ["waiting", "running", "queued", "completed", "failed", "cancelled"];

export function Runs() {
  const team = useTeam();
  const [filters, setFilters] = useSearchParams();
  const [starting, setStarting] = useState(false);
  const agents = useGet<Agent[]>("/agents").data ?? [];
  const runs = useInfiniteQuery({
    queryKey: [team.id, "/runs", filters.toString()],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams(filters);
      if (pageParam) query.set("before", pageParam);
      return call<Run[]>("GET", `/runs?limit=${PAGE}&${query}`, { team: team.id });
    },
    initialPageParam: "",
    getNextPageParam: (last) => (last.length === PAGE ? last.at(-1)?.id : undefined),
    refetchInterval: 5_000,
  });

  function filter(name: string, value: string) {
    setFilters((old) => {
      if (value) old.set(name, value);
      else old.delete(name);
      return old;
    });
  }

  return (
    <Page
      title="Runs"
      action={
        team.can("approver") &&
        agents.length > 0 && (
          <button type="button" className="primary" onClick={() => setStarting(!starting)}>
            Start a run
          </button>
        )
      }
    >
      {starting && <StartRun agents={agents} />}
      <div className="filters">
        <select
          aria-label="Status"
          value={filters.get("status") ?? ""}
          onChange={(e) => filter("status", e.target.value)}
        >
          <option value="">Any status</option>
          {STATUSES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select
          aria-label="Agent"
          value={filters.get("agent") ?? ""}
          onChange={(e) => filter("agent", e.target.value)}
        >
          <option value="">Any agent</option>
          {agents.map((a) => (
            <option key={a.id}>{a.name}</option>
          ))}
        </select>
      </div>
      <Loaded query={runs}>
        {({ pages }) =>
          pages.flat().length ? (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Request</th>
                    <th>Agent</th>
                    <th>Status</th>
                    <th>Started</th>
                  </tr>
                </thead>
                <tbody>
                  {pages.flat().map((run) => (
                    <tr key={run.id}>
                      <td className="clip">
                        <Link to={run.id}>{run.input}</Link>
                      </td>
                      <td>{run.agent_name}</td>
                      <td>
                        <Status of={run.status} />
                      </td>
                      <td>
                        <Ago at={run.created_at} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty">
              {filters.size ? "No runs match these filters." : "No runs yet."}
            </p>
          )
        }
      </Loaded>
      {runs.hasNextPage && (
        <button type="button" onClick={() => runs.fetchNextPage()}>
          Show older runs
        </button>
      )}
    </Page>
  );
}

function StartRun({ agents }: { agents: Agent[] }) {
  const navigate = useNavigate();
  const [key] = useState(() => crypto.randomUUID());
  const start = useSend<Record<string, string>, Run>("POST", "/runs", (body) => ({
    ...body,
    request_key: key,
  }));
  return (
    <form
      className="card"
      onSubmit={(e) => start.mutate(fields(e), { onSuccess: (run) => navigate(run.id) })}
    >
      <Field label="Agent">
        {(p) => (
          <select {...p} name="agent">
            {agents.map((a) => (
              <option key={a.id}>{a.name}</option>
            ))}
          </select>
        )}
      </Field>
      <Field label="What should it do?">
        {(p) => <textarea {...p} name="input" rows={4} required />}
      </Field>
      <Problem error={start.error} />
      <button type="submit" className="primary" disabled={start.isPending}>
        Start
      </button>
    </form>
  );
}
