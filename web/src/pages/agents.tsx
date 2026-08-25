import { Link } from "react-router";
import type { Agent } from "../api";
import { useGet } from "../team";
import { Ago, Loaded, Page } from "../ui";

const CONNECTED_FOR = 60_000;

export function Agents() {
  const agents = useGet<Agent[]>("/agents", 10_000);
  return (
    <Page title="Agents" intro="Agents appear here when their worker connects.">
      <Loaded query={agents}>
        {(agents) => (agents.length ? agents.map((a) => <Card key={a.id} agent={a} />) : null)}
      </Loaded>
    </Page>
  );
}

function Card({ agent }: { agent: Agent }) {
  const seen = agent.last_seen_at;
  const connected = seen !== null && Date.now() - Date.parse(seen) < CONNECTED_FOR;
  return (
    <article className="card">
      <h2>{agent.name}</h2>
      <p className="card-meta">
        {agent.model} ·{" "}
        {connected ? (
          <span className="status good">
            <span aria-hidden="true">✓</span> Worker connected
          </span>
        ) : (
          <span className="status bad">
            <span aria-hidden="true">✕</span> No worker connected
            {seen && (
              <>
                , last seen <Ago at={seen} />
              </>
            )}
          </span>
        )}{" "}
        · <Link to={`../runs?agent=${agent.name}`}>Runs</Link>
      </p>
      {agent.instructions && <p className="prose quote">{agent.instructions}</p>}
      {agent.tools.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Tool</th>
                <th>What it does</th>
                <th>Approval</th>
                <th>After a crash</th>
              </tr>
            </thead>
            <tbody>
              {agent.tools.map((tool) => (
                <tr key={tool.name}>
                  <td>
                    <code>{tool.name}</code>
                  </td>
                  <td>{tool.description}</td>
                  <td>{tool.needs_approval ? "Always asks" : "Runs by itself"}</td>
                  <td>{tool.retry_safe ? "Runs again" : "Asks a person"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}
