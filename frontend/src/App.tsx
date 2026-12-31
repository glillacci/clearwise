import { useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";

import { DEMO, DEV_USERS, getDevUser, homePath, setDevUser, userLabel, type DevUser } from "./api/devUser";
import logoReversed from "./assets/logo-reversed.svg";
import logo from "./assets/logo.svg";
import GitHubLink from "./components/GitHubLink";

// Route-level code splitting: store devices never download the review or admin screens.
const AdminData = lazy(() => import("./admin/AdminData"));
const ReductionRound = lazy(() => import("./store/ReductionRound"));
const ReviewDashboard = lazy(() => import("./central/ReviewDashboard"));

export default function App() {
  const [user, setUser] = useState<DevUser>(getDevUser);
  const home = homePath(user);

  return (
    <div className="shell">
      <header className="topbar">
        <NavLink to={home} className="brand">
          {/* The top bar is dark in light mode and light in dark mode, so the logo variants swap. */}
          <picture>
            <source media="(prefers-color-scheme: dark)" srcSet={logo} />
            <img src={logoReversed} alt="ClearWise" width={120} height={28} />
          </picture>
        </NavLink>
        {user.role === "store" && !DEMO && <span className="topbar-meta">{user.storeId}</span>}
        {user.role === "admin" && (
          <nav className="topnav" aria-label="Sections">
            <NavLink to="/admin">Data</NavLink>
            <NavLink to="/review">Review</NavLink>
          </nav>
        )}
        <DevUserSwitcher user={user} onChange={setUser} />
        <GitHubLink />
      </header>
      {DEMO && (
        <p className="demo-note">
          This is a demo with simulated shops. Use the menu at the top to try each role. Everyone shares the
          same data, and it resets regularly.
        </p>
      )}
      <main>
        <Suspense fallback={<p className="muted pad">Loading…</p>}>
          <Routes>
            <Route path="/" element={<Navigate to={home} replace />} />
            <Route
              path="/store"
              element={user.role === "store" ? <ReductionRound key={user.userId} /> : <Navigate to={home} />}
            />
            <Route
              path="/admin/*"
              element={user.role === "admin" ? <AdminData key={user.userId} /> : <Navigate to={home} />}
            />
            <Route path="/review/*" element={<ReviewDashboard key={user.userId} />} />
            <Route path="*" element={<p className="pad">This page doesn’t exist.</p>} />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}

function DevUserSwitcher({ user, onChange }: { user: DevUser; onChange: (u: DevUser) => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  return (
    <label className="dev-switch" title={DEMO ? "Try ClearWise as each kind of user" : "Development only: pretend to be another user"}>
      <span>Signed in as</span>
      <select
        value={user.userId}
        onChange={(e) => {
          const next = DEV_USERS.find((u) => u.userId === e.target.value)!;
          setDevUser(next);
          onChange(next);
          queryClient.clear();
          navigate(homePath(next));
        }}
      >
        {DEV_USERS.map((u) => (
          <option key={u.userId} value={u.userId}>
            {userLabel(u)}
          </option>
        ))}
      </select>
    </label>
  );
}
