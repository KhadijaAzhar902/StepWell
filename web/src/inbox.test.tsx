import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Role, StepStatus } from "./api";
import { App } from "./app";

afterEach(cleanup);

function openInbox(role: Role, status: StepStatus, answer = { status: 200, body: {} as object }) {
  const step = {
    ...{ id: "s1", run_id: "r1", name: "refund", kind: "tool", input: { cents: 6400 } },
    ...{ status, error: "the worker stopped", created_at: new Date().toISOString() },
  };
  const replies: Record<string, unknown> = {
    "/v1/me": { email: "a@b.c", name: "A", teams: [{ id: "t1", name: "T", role }] },
    "/v1/inbox": [{ step, run: { id: "r1", agent_name: "refunds", input: "Money back?" } }],
    "/v1/usage": { tokens: 0, limit: null, paused: false, days: [] },
  };
  const sent = vi.fn();
  vi.stubGlobal("fetch", async (url: string, request: RequestInit) => {
    if (request.method === "GET") return Response.json(replies[url]);
    sent(url, JSON.parse(request.body as string));
    return Response.json(answer.body, { status: answer.status });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/t1/inbox"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return sent;
}

test("declining sends the note", async () => {
  const sent = openInbox("approver", "awaiting_approval");
  await userEvent.type(await screen.findByLabelText("Note (optional)"), "Too much");
  await userEvent.click(screen.getByRole("button", { name: "Decline" }));
  expect(sent).toHaveBeenCalledWith("/v1/steps/s1/decision", { approve: false, note: "Too much" });
});

test("an action in doubt asks what happened and never offers to approve", async () => {
  const sent = openInbox("admin", "unknown");
  await screen.findByText(/Did this happen/);
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "It happened" }));
  expect(sent).toHaveBeenCalledWith("/v1/steps/s1/resolution", {
    resolution: "happened",
    note: null,
  });
});

test("viewers see the action but cannot decide", async () => {
  openInbox("viewer", "awaiting_approval");
  await screen.findByText("You can view this, but only approvers can decide.");
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("a refusal is explained", async () => {
  const detail = "this action is not waiting for approval";
  openInbox("approver", "awaiting_approval", { status: 409, body: { detail } });
  await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
});
