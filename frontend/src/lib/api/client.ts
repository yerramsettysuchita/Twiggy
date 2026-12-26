/**
 * Typed API client. Types come from the backend's OpenAPI schema (npm run api:types), so a renamed field in
 * FastAPI breaks `npm run typecheck` here instead of breaking a screen at runtime.
 */
import createClient, { type Middleware } from "openapi-fetch"
import { inr } from "../utils"
import type { components, paths } from "./schema"

export type Schemas = components["schemas"]
export type Profile = Schemas["ProfileOut"]
export type RestaurantCard = Schemas["RestaurantCardView"] // REST search cards carry photo_dishes (MCP cards do not)
export type Menu = Schemas["MenuView"]
export type DishView = Schemas["DishView"]
export type Cart = Schemas["CartView"]
export type Preview = Schemas["PreviewView"] // REST previews may carry a delivery slot (MCP previews do not)
export type Order = Schemas["OrderView"]
export type Landmark = Schemas["LandmarkOut"]
export type Bill = Schemas["Bill"]
export type Category = Schemas["CategoryOut"]
export type CategoryPage = Schemas["CategoryPage"]

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "")
const TOKEN_KEY = "twiggy.token"

export function getToken(): string | null {
  return typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY)
}
export function setToken(token: string | null) {
  if (token) window.localStorage.setItem(TOKEN_KEY, token)
  else window.localStorage.removeItem(TOKEN_KEY)
}

const auth: Middleware = {
  onRequest({ request }) {
    const token = getToken()
    if (token) request.headers.set("Authorization", `Bearer ${token}`)
    return request
  },
}

export const api = createClient<paths>({ baseUrl: API_URL })
api.use(auth)

/** The backend's error body: {"error": {"code", "message", "alternatives"?, "next_step"?}} */
export type ApiError = { code: string; message: string; alternatives?: unknown[]; next_step?: string }

export function errorOf(e: unknown): ApiError {
  const body = (e as { error?: ApiError; detail?: unknown }) || {}
  if (body.error?.message) return { ...body.error, message: inr(body.error.message) }
  if (Array.isArray(body.detail)) return { code: "INVALID_INPUT", message: "Please check the form fields." }
  return { code: "NETWORK", message: "Could not reach Twiggy. Check your connection and try again." }
}

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"] as const
export const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "jain", label: "Jain" },
  { value: "nonveg", label: "Non-veg" },
] as const
export const ALLERGENS = [
  { value: "dairy", label: "Dairy" },
  { value: "gluten", label: "Gluten" },
  { value: "soy", label: "Soy" },
  { value: "peanut", label: "Peanut" },
  { value: "tree_nut", label: "Tree nuts" },
  { value: "egg", label: "Egg" },
  { value: "shellfish", label: "Shellfish" },
  { value: "fish", label: "Fish" },
] as const
