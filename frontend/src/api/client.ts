import createClient, { type Middleware } from "openapi-fetch";

import { getDevUser } from "./devUser";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

const devAuth: Middleware = {
  onRequest({ request }) {
    const user = getDevUser();
    request.headers.set("X-Dev-User", user.userId);
    request.headers.set("X-Dev-Role", user.role);
    if (user.storeId) request.headers.set("X-Dev-Store", user.storeId);
    return request;
  },
};

// Typed client generated from the backend's OpenAPI schema (npm run gen:api).
export const api = createClient<paths>({ baseUrl: "/" });
api.use(devAuth);

/** Turn an API error body into a sentence for the UI. */
export function errorMessage(error: unknown): string {
  if (error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return "The server didn't respond as expected. Check your connection and try again.";
}

export const formatPrice = (value: string | number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(Number(value));

export const formatDiscount = (fraction: number) => `${Math.round(fraction * 100)}% off`;
