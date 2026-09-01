/** Routes and the frame around every page. */

import { useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, Outlet, Route, Routes, useNavigate, useParams } from "react-router";
import { ApiError, call, type InboxItem, type Usage } from "./api";
import { Agents } from "./pages/agents";
import { AcceptInvitation, SignIn, SignUp } from "./pages/auth";
import { Inbox } from "./pages/inbox";
import { Run } from "./pages/run";
import { Runs } from "./pages/runs";
import { Settings } from "./pages/settings";
import { UsagePage } from "./pages/usage";
import { useGet, useMe, useTeam } from "./team";
import { Problem } from "./ui";

const LAST_TEAM = "stepwell.team";

export function App() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignIn />} />
      <Route path="/sign-up" element={<SignUp />} />
      <Route path="/invitation" element={<AcceptInvitation />} />
      <Route path="/" element={<FirstTeam />} />
      <Route path="/:team" element={<Frame />}>
        <Route index element={<Navigate to="inbox" replace />} />
        <Route path="inbox" element={<Inbox />} />
        <Route path="runs" element={<Runs />} />
        <Route path="runs/:run" element={<Run />} />
        <Route path="agents" element={<Agents />} />
        <Route path="usage" element={<UsagePage />} />
        <Route path="settings" element={<Settings />} />
      </Route>
    </Routes>
  );
}

function FirstTeam() {
  const me = useMe();
  if (me.error) return <NotSignedIn error={me.error} />;
  if (!me.data) return null;
  const teams = me.data.teams;
  const team = teams.find((t) => t.id === localStorage.getItem(LAST_TEAM)) ?? teams[0];
  if (team) return <Navigate to={`/${team.id}/inbox`} replace />;
  return (
    <main className="narrow">
      <h1>You are not in a team</h1>
      <p>Ask an admin for a new invitation.</p>
    </main>
  );
}

function NotSignedIn({ error }: { error: Error }) {
  if (error instanceof ApiError && error.status === 401) {
    const next = location.pathname === "/" ? "" : `?next=${encodeURIComponent(location.pathname)}`;
    return <Navigate to={`/sign-in${next}`} replace />;
  }
  return (
    <main className="narrow">
      <Problem error={error} />
    </main>
  );
}

function Frame() {
  const me = useMe();
  const { team = "" } = useParams();
  if (me.error) return <NotSignedIn error={me.error} />;
  if (!me.data) return null;
  if (!me.data.teams.some((t) => t.id === team)) return <Navigate to="/" replace />;
  localStorage.setItem(LAST_TEAM, team);
  return (
    <div className="frame">
      <Sidebar />
      <main>
        <Paused />
        <Outlet />
      </main>
    </div>
  );
}

function Sidebar() {
  const me = useMe();
  const team = useTeam();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const waiting = useGet<InboxItem[]>("/inbox", 5_000).data?.length ?? 0;

  async function signOut() {
    await call("POST", "/sign-out").catch(() => undefined);
    queries.clear();
    navigate("/sign-in");
  }

  return (
    <nav className="sidebar" aria-label="Main">
      <div className="brand">
        <img src="/favicon.svg" alt="" /> Stepwell
      </div>
      {(me.data?.teams.length ?? 0) > 1 ? (
        <select
          aria-label="Team"
          value={team.id}
          onChange={(e) => navigate(`/${e.target.value}/inbox`)}
        >
          {me.data?.teams.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
      ) : (
        <p className="team-name">{me.data?.teams[0]?.name}</p>
      )}
      <NavLink to="inbox">Inbox {waiting > 0 && <span className="count">{waiting}</span>}</NavLink>
      <NavLink to="runs">Runs</NavLink>
      <NavLink to="agents">Agents</NavLink>
      <NavLink to="usage">Usage</NavLink>
      <NavLink to="settings">Settings</NavLink>
      <div className="signed-in">
        <span title={me.data?.email}>{me.data?.name}</span>
        <button type="button" className="link" onClick={signOut}>
          Sign out
        </button>
      </div>
    </nav>
  );
}

function Paused() {
  const usage = useGet<Usage>("/usage", 60_000).data;
  if (!usage?.paused) return null;
  return (
    <p className="problem" role="status">
      This team has reached its monthly token limit, so runs are paused. An admin can raise the
      limit in <NavLink to="settings">Settings</NavLink>.
    </p>
  );
}
