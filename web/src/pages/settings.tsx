import type { ReactNode } from "react";
import type { AuditEntry, Invitation, Key, Member, Role, Settings as TeamSettings } from "../api";
import { useGet, useMe, useSend, useTeam } from "../team";
import { Ago, Field, Loaded, Page, Problem, Secret } from "../ui";
import { fields, NewPassword } from "./auth";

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
      {admin && <Team />}
      <Password />
      {admin && <Audit />}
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
                      {ROLES.map(([role]) => (
                        <option key={role}>{role}</option>
                      ))}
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

function Team() {
  const settings = useGet<TeamSettings>("/settings");
  const change = useSend<Partial<TeamSettings> & { slack_webhook?: string | null }>(
    "PATCH",
    "/settings",
  );
  return (
    <Section title="Team">
      <Loaded query={settings}>
        {(now) => (
          <form
            onSubmit={(e) => {
              const form = fields(e);
              change.mutate({
                name: form.name,
                monthly_token_limit: form.limit ? Number(form.limit) : null,
                retention_days: form.days ? Number(form.days) : null,
                ...(form.slack ? { slack_webhook: form.slack } : {}),
              });
            }}
          >
            <Field label="Team name">
              {(p) => <input {...p} name="name" defaultValue={now.name} maxLength={100} required />}
            </Field>
            <Field
              label="Monthly token limit"
              hint="When it is reached, runs pause until next month. Leave empty for no limit."
            >
              {(p) => (
                <input
                  {...p}
                  name="limit"
                  type="number"
                  min={0}
                  defaultValue={now.monthly_token_limit ?? ""}
                />
              )}
            </Field>
            <Field
              label="Delete finished runs after (days)"
              hint="Usage totals and the audit log are kept. Leave empty to keep runs."
            >
              {(p) => (
                <input
                  {...p}
                  name="days"
                  type="number"
                  min={1}
                  max={3650}
                  defaultValue={now.retention_days ?? ""}
                />
              )}
            </Field>
            <Field
              label="Slack webhook"
              hint={
                now.slack_connected
                  ? "Connected. Paste a new address to replace it."
                  : "Tells a channel when an action needs a person. Tool inputs are never sent."
              }
            >
              {(p) => (
                <input
                  {...p}
                  name="slack"
                  type="url"
                  placeholder="https://hooks.slack.com/services/…"
                />
              )}
            </Field>
            <Problem error={change.error} />
            <div className="buttons">
              <button type="submit" className="primary" disabled={change.isPending}>
                Save
              </button>
              {now.slack_connected && (
                <button type="button" onClick={() => change.mutate({ slack_webhook: null })}>
                  Disconnect Slack
                </button>
              )}
              {change.isSuccess && <output>Saved.</output>}
            </div>
          </form>
        )}
      </Loaded>
    </Section>
  );
}

function Password() {
  const change = useSend<Record<string, string>>("POST", "/me/password");
  return (
    <Section title="Your password">
      <form
        onSubmit={(e) => {
          const form = e.currentTarget;
          change.mutate(fields(e), { onSuccess: () => form.reset() });
        }}
      >
        <Field label="Current password">
          {(p) => (
            <input {...p} name="old" type="password" autoComplete="current-password" required />
          )}
        </Field>
        <NewPassword name="new" />
        <Problem error={change.error} />
        <div className="buttons">
          <button type="submit" disabled={change.isPending}>
            Change password
          </button>
          {change.isSuccess && <output>Changed. Other browsers were signed out.</output>}
        </div>
      </form>
    </Section>
  );
}

function Audit() {
  const audit = useGet<AuditEntry[]>("/audit");
  return (
    <Section title="Audit log">
      <Loaded query={audit}>
        {(entries) => (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Who</th>
                  <th>What</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.id}>
                    <td>
                      <Ago at={e.created_at} />
                    </td>
                    <td>{e.actor}</td>
                    <td>{e.action.replace(/[._]/g, " ")}</td>
                    <td className="clip">
                      {[e.target, ...Object.values(e.details)].filter((v) => v !== null).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Loaded>
    </Section>
  );
}
