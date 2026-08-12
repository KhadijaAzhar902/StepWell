import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { FormEvent, ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { call } from "../api";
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

function Email() {
  return (
    <Field label="Work email">
      {(p) => <input {...p} name="email" type="email" autoComplete="email" required />}
    </Field>
  );
}
