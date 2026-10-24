import { useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";

import { DEV_USERS, getDevUser, setDevUser, type DevUser } from "./api/devUser";

// Route-level code splitting: store devices never download the review screens.
const ReductionRound = lazy(() => import("./store/ReductionRound"));
const ReviewDashboard = lazy(() => import("./central/ReviewDashboard"));

export default function App() {
  const [user, setUser] = useState<DevUser>(getDevUser);
  const home = user.role === "store" ? "/store" : "/review";

  return (
    <div className="shell">
      <header className="topbar">
        <NavLink to={home} className="brand">
          Clearance
        </NavLink>
        {user.role === "store" && <span className="topbar-meta">{user.storeId}</span>}
        <DevUserSwitcher user={user} onChange={setUser} />
      </header>
      <main>
        <Suspense fallback={<p className="muted pad">Loading…</p>}>
          <Routes>
            <Route path="/" element={<Navigate to={home} replace />} />
            <Route
              path="/store"
              element={user.role === "store" ? <ReductionRound key={user.userId} /> : <Navigate to="/review" />}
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
    <label className="dev-switch" title="Development only: pretend to be another user">
      <span>Signed in as</span>
      <select
        value={user.userId}
        onChange={(e) => {
          const next = DEV_USERS.find((u) => u.userId === e.target.value)!;
          setDevUser(next);
          onChange(next);
          queryClient.clear();
          navigate(next.role === "store" ? "/store" : "/review");
        }}
      >
        {DEV_USERS.map((u) => (
          <option key={u.userId} value={u.userId}>
            {u.role === "store" ? `${u.userId} (${u.storeId})` : `${u.userId} (central)`}
          </option>
        ))}
      </select>
    </label>
  );
}
