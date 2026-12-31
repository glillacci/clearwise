// Development-only identity. The backend trusts these headers while CLEARWISE_DEV_AUTH is on.
// TODO(auth): replace with a real login: built-in accounts or store-device PIN, or OIDC when the
// retailer enables it (ADR-0012).

export type DevUser = { userId: string; role: "store" | "central" | "admin"; storeId?: string };

/** The hosted demo build (docs/hosted-demo.md): simulated data that anyone can change. */
export const DEMO = import.meta.env.VITE_DEMO === "true";

const KEY = "clearwise.devUser";

export const DEV_USERS: DevUser[] = [
  { userId: "colleague-1", role: "store", storeId: "store-001" },
  { userId: "colleague-2", role: "store", storeId: "store-002" },
  { userId: "reviewer-1", role: "central" },
  { userId: "admin-1", role: "admin" },
];

const DEMO_LABELS: Record<string, string> = {
  "colleague-1": "Colleague, store 1",
  "colleague-2": "Colleague, store 2",
  "reviewer-1": "Central reviewer",
  "admin-1": "Administrator",
};

export const userLabel = (user: DevUser) =>
  (DEMO && DEMO_LABELS[user.userId]) || `${user.userId} (${user.role === "store" ? user.storeId : user.role})`;

export const homePath = (user: DevUser) =>
  user.role === "store" ? "/store" : user.role === "admin" ? "/admin" : "/review";

export function getDevUser(): DevUser {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as DevUser;
  } catch {
    // Storage unavailable: fall through to the default.
  }
  return DEV_USERS[0];
}

export function setDevUser(user: DevUser): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(user));
  } catch {
    // Ignore: the choice just won't survive a reload.
  }
}
