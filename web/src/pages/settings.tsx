import type { ReactNode } from "react";
import type { Member, Role } from "../api";
import { useGet, useMe, useSend, useTeam } from "../team";
import { Loaded, Page, Problem } from "../ui";

const ROLES: [Role, string][] = [
  ["viewer", "Viewer: can look"],
  ["approver", "Approver: can also start, approve and cancel runs"],
  ["admin", "Admin: can also manage people, keys and settings"],
];

export function Settings() {
  const admin = useTeam().can("admin");
  return (
    <Page title="Settings">
      <People admin={admin} />
    </Page>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function RoleOptions() {
  return ROLES.map(([role, label]) => (
    <option key={role} value={role}>
      {label}
    </option>
  ));
}

function People({ admin }: { admin: boolean }) {
  const members = useGet<Member[]>("/members");
  const me = useMe().data?.email;
  const change = useSend<{ id: string; role: string }>(
    "PUT",
    ({ id }) => `/members/${id}`,
    ({ role }) => ({ role }),
  );
  const remove = useSend<string>(
    "DELETE",
    (id) => `/members/${id}`,
    () => undefined,
  );
  return (
    <Section title="People">
      <Problem error={change.error ?? remove.error} />
      <Loaded query={members}>
        {(members) => (
          <ul className="rows">
            {members.map((m) => (
              <li key={m.id}>
                <span>
                  {m.name} <small>{m.email}</small>
                </span>
                {admin ? (
                  <>
                    <select
                      aria-label={`Role of ${m.name}`}
                      value={m.role}
                      onChange={(e) => change.mutate({ id: m.id, role: e.target.value })}
                    >
                      <RoleOptions />
                    </select>
                    <button
                      type="button"
                      onClick={() =>
                        confirm(`Remove ${m.email === me ? "yourself" : m.name} from this team?`) &&
                        remove.mutate(m.id)
                      }
                    >
                      Remove
                    </button>
                  </>
                ) : (
                  <span>{m.role}</span>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}
