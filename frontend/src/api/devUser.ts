// Development-only identity. The backend trusts these headers while CLEARWISE_DEV_AUTH is on.
// TODO(auth): replace with a real login: built-in accounts or store-device PIN, or OIDC when the
// retailer enables it (ADR-0012, proposed).

export type DevUser = { userId: string; role: "store" | "central"; storeId?: string };

const KEY = "clearwise.devUser";

export const DEV_USERS: DevUser[] = [
  { userId: "colleague-1", role: "store", storeId: "store-001" },
  { userId: "colleague-2", role: "store", storeId: "store-002" },
  { userId: "reviewer-1", role: "central" },
];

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
