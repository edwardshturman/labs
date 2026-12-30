// Shared by the site and the server in whiteboard/, so it can't import from either.

/** The real board is 1829 × 1219 mm. Points are whole half-millimetres from its top left. */
export const WIDTH = 3658
export const HEIGHT = 2438
/** Thicker than a real marker, as the ASCII filter loses thin lines. */
export const MARKER = 40

/** The markers on the real board's tray, from left to right. */
export const COLORS = {
  green: "#0f6b45",
  black: "#17171a",
  blue: "#1f86e0",
  red: "#d0202e"
} as const
export type Color = keyof typeof COLORS
export type Tool = Color | "eraser"

/** x and y take turns, so this is twice the number of points in a stroke. */
export const MAX_COORDINATES = 4000
export const MAX_STROKES = 3000

/**
 * What a browser asks for. Yjs is read-only to browsers: the server checks each request and makes the change itself,
 * so nobody can sign a stroke with someone else's name.
 */
export type Request =
  | { type: "auth"; token: string }
  /** `from` is how many coordinates came before these, so sending some of them twice is harmless. */
  | { type: "draw"; id: string; color: Color; from: number; points: number[] }
  | { type: "erase"; ids: string[] }

export type Reply =
  /** Only for approved visitors. `you` is set in answer to `auth`. */
  | { type: "authors"; you?: string; names: Record<string, string | null> }
  /** It won't keep this stroke: the board is full, or someone already erased it. */
  | { type: "refused"; id: string }
  /** The token ran out. Get another, and send whatever is missing again. */
  | { type: "expired" }

export const TOKEN_AUDIENCE = "labs-whiteboard"
