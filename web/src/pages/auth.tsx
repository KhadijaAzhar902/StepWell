import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { FormEvent, ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { ApiError, call, type Team } from "../api";
import { useMe } from "../team";
import { Field, Problem } from "../ui";

/** Reads a form's fields as text. */
export function fields(event: FormEvent<HTMLFormElement>): Record<string, string> {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="narrow">
      <title>{`${title} · Stepwell`}</title>
      <div className="brand">
        <img src="/favicon.svg" alt="" /> Stepwell
      </div>
      <h1>{title}</h1>
      {children}
    </main>
  );
}

function useEnter(path: string, next: string) {
  const queries = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: (body: unknown) => call("POST", path, { body }),
    onSuccess: () => {
      queries.clear();
      navigate(next, { replace: true });
    },
  });
}

export function SignIn() {
  const next = useSearchParams()[0].get("next") ?? "/";
  // Only paths inside this app, so that a crafted link cannot send people elsewhere.
  const enter = useEnter("/sign-in", /^\/(?![/\\])/.test(next) ? next : "/");
  return (
    <Card title="Sign in">
      <form onSubmit={(e) => enter.mutate(fields(e))}>
        <Email />
        <Field label="Password">
          {(p) => (
            <input
              {...p}
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          )}
        </Field>
        <Problem error={enter.error} />
        <button type="submit" className="primary" disabled={enter.isPending}>
          Sign in
        </button>
      </form>
      <p>
        New to Stepwell? <Link to="/sign-up">Create an account</Link>
      </p>
    </Card>
  );
}

export function SignUp() {
  const enter = useEnter("/sign-up", "/");
  return (
    <Card title="Create your account">
      <form onSubmit={(e) => enter.mutate(fields(e))}>
        <NameField />
        <Email />
        <NewPassword />
        <Field label="Team name">
          {(p) => <input {...p} name="team" maxLength={100} autoComplete="organization" required />}
        </Field>
        <Problem error={enter.error} />
        <button type="submit" className="primary" disabled={enter.isPending}>
          Create account
        </button>
      </form>
      <p>
        Already have an account? <Link to="/sign-in">Sign in</Link>
      </p>
    </Card>
  );
}

export function NewTeam() {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: (body: unknown) => call<Team>("POST", "/teams", { body }),
    onSuccess: async (team) => {
      await queries.invalidateQueries({ queryKey: ["me"] });
      navigate(`/${team.id}/inbox`);
    },
  });
  return (
    <Card title="Create a team">
      <form onSubmit={(e) => create.mutate(fields(e))}>
        <Field label="Team name" hint="Each team has its own agents, people and keys.">
          {(p) => <input {...p} name="name" maxLength={100} required />}
        </Field>
        <Problem error={create.error} />
        <button type="submit" className="primary" disabled={create.isPending}>
          Create team
        </button>
      </form>
      <p>
        <Link to="/">Back</Link>
      </p>
    </Card>
  );
}

export function AcceptInvitation() {
  // After the #, so that the secret is never sent to a server or written to its log.
  const token = useLocation().hash.slice(1);
  const me = useMe();
  const invitation = useQuery({
    queryKey: ["invitation", token],
    queryFn: () =>
      call<{ team: string; email: string }>("POST", "/invitations/look-up", { body: { token } }),
  });
  const join = useEnter("/sign-up", "/");
  const accept = useEnter("/invitations/accept", "/");
  if (invitation.error) {
    return (
      <Card title="This invitation does not work">
        <Problem error={invitation.error} />
        <p>Ask the person who invited you for a new link.</p>
      </Card>
    );
  }
  if (!invitation.data || me.isPending) return null;
  const { team, email } = invitation.data;
  if (me.data) {
    return (
      <Card title={`Join ${team}`}>
        <p>You are signed in as {me.data.email}.</p>
        <Problem error={accept.error} />
        <button
          type="button"
          className="primary"
          disabled={accept.isPending}
          onClick={() => accept.mutate({ token })}
        >
          Join {team}
        </button>
      </Card>
    );
  }
  return (
    <Card title={`Join ${team}`}>
      <form onSubmit={(e) => join.mutate({ ...fields(e), email, invitation: token })}>
        <p>Create an account for {email}.</p>
        <NameField />
        <NewPassword />
        <Problem error={join.error} />
        {join.error instanceof ApiError && join.error.status === 409 && (
          <p>
            <Link to={`/sign-in?next=${encodeURIComponent(`/invitation#${token}`)}`}>
              Sign in to accept it
            </Link>
          </p>
        )}
        <button type="submit" className="primary" disabled={join.isPending}>
          Join {team}
        </button>
      </form>
    </Card>
  );
}

function NameField() {
  return (
    <Field label="Your name">
      {(p) => <input {...p} name="name" maxLength={100} autoComplete="name" required />}
    </Field>
  );
}

function Email() {
  return (
    <Field label="Work email">
      {(p) => <input {...p} name="email" type="email" autoComplete="email" required />}
    </Field>
  );
}

export function NewPassword({ name = "password" }: { name?: string }) {
  return (
    <Field label="New password" hint="At least 12 characters.">
      {(p) => (
        <input
          {...p}
          name={name}
          type="password"
          minLength={12}
          maxLength={200}
          autoComplete="new-password"
          required
        />
      )}
    </Field>
  );
}
