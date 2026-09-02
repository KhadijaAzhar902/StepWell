import type { ReactNode } from "react";
import type { Invitation, Key, Member, Role } from "../api";
import { useGet, useMe, useSend, useTeam } from "../team";
import { Ago, Field, Loaded, Page, Problem, Secret } from "../ui";
import { fields } from "./auth";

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
      {admin && <Invitations />}
      {admin && <Keys />}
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

function Invitations() {
  const invitations = useGet<Invitation[]>("/invitations");
  const invite = useSend<Record<string, string>, Invitation & { token: string }>(
    "POST",
    "/invitations",
  );
  const withdraw = useSend<string>(
    "DELETE",
    (id) => `/invitations/${id}`,
    () => undefined,
  );
  return (
    <Section title="Invite someone">
      <form
        className="inline"
        onSubmit={(e) => {
          const form = e.currentTarget;
          invite.mutate(fields(e), { onSuccess: () => form.reset() });
        }}
      >
        <Field label="Email">{(p) => <input {...p} name="email" type="email" required />}</Field>
        <Field label="Role">
          {(p) => (
            <select {...p} name="role" defaultValue="approver">
              <RoleOptions />
            </select>
          )}
        </Field>
        <button type="submit" className="primary" disabled={invite.isPending}>
          Create invitation
        </button>
      </form>
      <Problem error={invite.error ?? withdraw.error} />
      {invite.data && (
        <Secret value={`${location.origin}/invitation#${invite.data.token}`}>
          Send this link to {invite.data.email}. It works once, for 7 days, and is not shown again.
        </Secret>
      )}
      <Loaded query={invitations}>
        {(list) => (
          <ul className="rows">
            {list.map((i) => (
              <li key={i.id}>
                <span>
                  {i.email} <small>invited as {i.role}</small>
                </span>
                <button type="button" onClick={() => withdraw.mutate(i.id)}>
                  Withdraw
                </button>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

function Keys() {
  const keys = useGet<Key[]>("/keys");
  const create = useSend<Record<string, string>, Key & { secret: string }>("POST", "/keys");
  const revoke = useSend<string>(
    "DELETE",
    (id) => `/keys/${id}`,
    () => undefined,
  );
  return (
    <Section title="API keys">
      <form
        className="inline"
        onSubmit={(e) => {
          const form = e.currentTarget;
          create.mutate(fields(e), { onSuccess: () => form.reset() });
        }}
      >
        <Field label="Name">{(p) => <input {...p} name="name" maxLength={100} required />}</Field>
        <Field label="Used for">
          {(p) => (
            <select {...p} name="scope">
              <option value="worker">Workers: run agents, never approve</option>
              <option value="manage">Your backend: start, approve and cancel runs</option>
            </select>
          )}
        </Field>
        <button type="submit" className="primary" disabled={create.isPending}>
          Create key
        </button>
      </form>
      <Problem error={create.error ?? revoke.error} />
      {create.data && (
        <Secret value={create.data.secret}>
          Copy the key “{create.data.name}” now. It is not shown again.
        </Secret>
      )}
      <Loaded query={keys}>
        {(list) => (
          <ul className="rows">
            {list.map((k) => (
              <li key={k.id}>
                <span>
                  {k.name}{" "}
                  <small>
                    {k.scope} key, created <Ago at={k.created_at} />
                  </small>
                </span>
                <button
                  type="button"
                  onClick={() =>
                    confirm(`Revoke “${k.name}”? Programs using it stop working at once.`) &&
                    revoke.mutate(k.id)
                  }
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}
