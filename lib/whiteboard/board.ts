import YProvider from "y-partyserver/provider"
import * as Y from "yjs"
import {
  MARKER,
  MAX_COORDINATES,
  MAX_STROKES,
  type Color,
  type Reply,
  type Request
} from "./protocol"

export interface Stroke {
  id: string
  color: Color
  /** Missing until the server has seen the stroke, so it's ours. */
  author?: string
  points: readonly number[]
}

export type BoardStatus =
  | "watching" // can look, not draw
  | "connecting"
  | "drawing" // can draw
  | "full" // can only erase

export type Board = ReturnType<typeof joinBoard>

const SEND_EVERY = 100 // ms
const RENEW_AFTER = 8 * 60_000 // tokens last 10 minutes
const RETRY_AFTER = 10_000
const ERASE_AT_ONCE = 1000 // ids, to fit in a message

/** The shared drawing. Everyone can watch it change; approved visitors can also draw and erase. */
export function joinBoard(url: string, signedIn: boolean) {
  const doc = new Y.Doc()
  const shared = doc.getMap<Y.Map<unknown>>("strokes")
  const provider = new YProvider(url, "board", doc, {
    prefix: "/board",
    disableBc: true
  })
  provider.awareness.setLocalState(null) // nobody sees who's present

  // Ours, shown right away, until the server's copy has caught up.
  const drawing = new Map<
    string,
    { color: Color; points: number[]; sent: number; done: boolean }
  >()
  const erasing = new Set<string>()
  let names: Record<string, string | null> = {}
  let you: string | undefined
  let refused = !signedIn
  let sending: ReturnType<typeof setTimeout> | undefined
  let renewal: ReturnType<typeof setTimeout> | undefined
  let asking: AbortController | undefined
  let left = false

  // Read out of Yjs once, until they change.
  const known = new Map<string, Stroke & { n: number }>()
  let cached: Stroke[] | undefined

  const listeners = new Set<() => void>()
  let version = 0
  const changed = () => {
    version++
    cached = undefined
    for (const listener of listeners) listener()
  }

  const send = (request: Request) =>
    provider.sendMessage(JSON.stringify(request))
  const flush = () => {
    clearTimeout(sending)
    sending = undefined
    if (!you) return // sent again from the start once we're back
    for (const [id, stroke] of drawing) {
      if (stroke.sent === stroke.points.length) continue
      send({
        type: "draw",
        id,
        color: stroke.color,
        from: stroke.sent,
        points: stroke.points.slice(stroke.sent)
      })
      stroke.sent = stroke.points.length
    }
  }

  const sendErased = (ids: string[]) => {
    for (let i = 0; i < ids.length; i += ERASE_AT_ONCE)
      send({ type: "erase", ids: ids.slice(i, i + ERASE_AT_ONCE) })
  }

  const authorize = async () => {
    if (left) return
    clearTimeout(renewal)
    asking?.abort()
    const { signal } = (asking = new AbortController())
    let wait = RETRY_AFTER
    try {
      const response = await fetch("/api/whiteboard", { signal })
      if (response.ok) {
        const { token } = await response.json()
        // if it's down, connecting again asks for another
        if (signal.aborted || !provider.wsconnected) return
        send({ type: "auth", token })
        wait = RENEW_AFTER
      } else if (response.status < 500 || response.status === 503) {
        // signed out, or no longer approved
        refused = true
        you = undefined
        drawing.clear()
        erasing.clear()
        return changed()
      }
    } catch {} // offline
    if (!signal.aborted) renewal = setTimeout(authorize, wait)
  }

  provider.on("status", ({ status }: { status: string }) => {
    if (status === "connected") {
      if (!refused) void authorize()
    } else if (you) {
      you = undefined
      changed()
    }
  })
  provider.on("custom-message", (message: string) => {
    const reply: Reply = JSON.parse(message)
    if (reply.type === "expired") {
      you = undefined
      void authorize()
    } else if (reply.type === "refused") {
      drawing.delete(reply.id)
    } else {
      names = { ...names, ...reply.names }
      if (reply.you) {
        const back = !you
        you = reply.you
        if (back) {
          for (const stroke of drawing.values()) stroke.sent = 0
          flush()
          sendErased([...erasing])
        }
      }
    }
    changed()
  })

  shared.observeDeep((events) => {
    for (const event of events) {
      if (event.target !== shared) {
        known.delete(event.path[0] as string)
        continue
      }
      for (const [id, { action }] of event.changes.keys) {
        known.delete(id)
        if (action !== "delete") continue
        drawing.delete(id)
        erasing.delete(id)
      }
    }
    for (const [id, { points, done }] of drawing) {
      const copy = shared.get(id)?.get("points") as Y.Array<number> | undefined
      if (done && copy && copy.length >= points.length) drawing.delete(id)
    }
    changed()
  })

  /** In the order they were drawn. */
  const strokes = (): readonly Stroke[] => {
    if (cached) return cached
    const theirs: (Stroke & { n: number })[] = []
    for (const [id, stroke] of shared) {
      if (erasing.has(id) || drawing.has(id)) continue
      let copy = known.get(id)
      if (!copy) {
        copy = {
          id,
          n: stroke.get("n") as number,
          color: stroke.get("color") as Color,
          author: stroke.get("author") as string,
          points: (stroke.get("points") as Y.Array<number>).toArray()
        }
        known.set(id, copy)
      }
      theirs.push(copy)
    }
    cached = theirs.sort((a, b) => a.n - b.n)
    for (const [id, { color, points }] of drawing)
      cached.push({ id, color, author: you, points })
    return cached
  }

  return {
    strokes,
    get version() {
      return version
    },
    get status(): BoardStatus {
      if (refused) return "watching"
      if (!you) return "connecting"
      return shared.size >= MAX_STROKES ? "full" : "drawing"
    },
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => void listeners.delete(listener)
    },
    /** Undefined when signed out, as names are only for approved visitors. */
    authorOf({ author }: Stroke) {
      if (refused) return
      if (!author || author === you) return "you"
      return author in names ? names[author] || "someone" : undefined
    },
    /** The topmost stroke under a point. */
    strokeAt(x: number, y: number, reach = 0) {
      return strokes().findLast(({ points }) =>
        touches(points, x, y, MARKER / 2 + reach)
      )
    },
    begin(color: Color, x: number, y: number) {
      const id = randomId()
      drawing.set(id, { color, points: [x, y], sent: 0, done: false })
      sending ??= setTimeout(flush, SEND_EVERY)
      changed()
      return id
    },
    /** False once the stroke can't grow: it's as long as it can be, or someone erased it. */
    extend(id: string, x: number, y: number) {
      const stroke = drawing.get(id)
      if (!stroke || stroke.points.length >= MAX_COORDINATES) return false
      stroke.points.push(x, y)
      sending ??= setTimeout(flush, SEND_EVERY)
      changed()
      return true
    },
    end(id: string) {
      const stroke = drawing.get(id)
      if (!stroke) return
      stroke.done = true
      flush()
    },
    erase(ids: string[]) {
      if (!ids.length) return
      flush()
      for (const id of ids) {
        drawing.delete(id)
        erasing.add(id)
      }
      if (you) sendErased(ids)
      changed()
    },
    leave() {
      flush()
      left = true
      asking?.abort()
      clearTimeout(renewal)
      listeners.clear()
      provider.destroy()
      doc.destroy()
    }
  }
}

/** crypto.randomUUID needs https, which a phone testing over the local network doesn't have. */
function randomId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(12)), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("")
}

/** Follows the same curves as `paint`. */
function touches(
  points: readonly number[],
  x: number,
  y: number,
  reach: number
) {
  const box = boxOf(points)
  if (
    x < box.left - reach ||
    x > box.right + reach ||
    y < box.top - reach ||
    y > box.bottom + reach
  )
    return false
  let ax = points[0]
  let ay = points[1]
  if (Math.hypot(x - ax, y - ay) <= reach) return true
  const lineTo = (bx: number, by: number) => {
    const [dx, dy] = [bx - ax, by - ay]
    const along = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)
    const t = Math.min(1, Math.max(0, along))
    const near = Math.hypot(x - ax - t * dx, y - ay - t * dy) <= reach
    ax = bx
    ay = by
    return near
  }
  for (let i = 2; i < points.length - 2; i += 2) {
    const [fromX, fromY, cx, cy] = [ax, ay, points[i], points[i + 1]]
    const toX = (cx + points[i + 2]) / 2
    const toY = (cy + points[i + 3]) / 2
    // how far the curve is from a straight line
    const bend = Math.hypot(fromX - 2 * cx + toX, fromY - 2 * cy + toY) / 4
    const parts = bend < 4 ? 1 : 6
    for (let part = 1; part <= parts; part++) {
      const t = part / parts
      const [a, b, c] = [(1 - t) ** 2, 2 * t * (1 - t), t ** 2]
      if (lineTo(a * fromX + b * cx + c * toX, a * fromY + b * cy + c * toY))
        return true
    }
  }
  return lineTo(points[points.length - 2], points[points.length - 1])
}

type BoundingBox = {
  left: number
  top: number
  right: number
  bottom: number
  length: number // of the points it's for, as they grow while drawing
}
const boxes = new WeakMap<readonly number[], BoundingBox>()

function boxOf(points: readonly number[]) {
  let box = boxes.get(points)
  if (!box) {
    const [x, y] = points
    box = { left: x, top: y, right: x, bottom: y, length: 0 }
    boxes.set(points, box)
  }
  for (; box.length < points.length; box.length += 2) {
    const x = points[box.length]
    const y = points[box.length + 1]
    box.left = Math.min(box.left, x)
    box.right = Math.max(box.right, x)
    box.top = Math.min(box.top, y)
    box.bottom = Math.max(box.bottom, y)
  }
  return box
}
