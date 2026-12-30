import { jwtVerify } from "jose"
import type { Connection, WSMessage } from "partyserver"
import { YServer } from "y-partyserver"
import * as Y from "yjs"
import {
  COLORS,
  HEIGHT,
  MAX_COORDINATES,
  MAX_STROKES,
  TOKEN_AUDIENCE,
  WIDTH,
  type Reply,
  type Request as BoardRequest
} from "../../lib/whiteboard/protocol.ts"

/** Who a connection belongs to, once it has shown a token. Kept while the server sleeps. */
type Session = { author: string; expires: number }

const FULL_ROW = 16_000 // bytes
const COMPACT_AFTER = 100 // rows
const CHUNK = 1_000_000 // bytes; a row holds at most 2 MB
const MAX_MESSAGE = 64_000
/** How much one connection can send: at once, and per second after that. Anyone can connect, and each sync sends them
 *  the whole board. */
const ALLOWED = {
  syncs: { burst: 10, rate: 0.1 },
  requests: { burst: 600, rate: 100 }
}

export class Whiteboard extends YServer<Env> {
  static override options = { hibernate: true }

  private readonly strokes = this.document.getMap<Y.Map<unknown>>("strokes")
  private readonly spent = new Map<string, { amount: number; at: number }>()
  private row: { id: number; data: Uint8Array } | undefined
  private rows = 0
  private last = 0 // the highest stroke number so far

  override async onLoad() {
    const { sql } = this.ctx.storage
    sql.exec(
      "CREATE TABLE IF NOT EXISTS snapshot (part INTEGER PRIMARY KEY, data BLOB NOT NULL)"
    )
    sql.exec(
      "CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY, data BLOB NOT NULL)"
    )
    sql.exec(
      "CREATE TABLE IF NOT EXISTS authors (id TEXT PRIMARY KEY, name TEXT) WITHOUT ROWID"
    )
    const read = (query: string) =>
      sql
        .exec<{ data: ArrayBuffer }>(query)
        .toArray()
        .map(({ data }) => new Uint8Array(data))
    const snapshot = read("SELECT data FROM snapshot ORDER BY part")
    const updates = read("SELECT data FROM updates ORDER BY id")
    this.document.transact(() => {
      if (snapshot.length) Y.applyUpdate(this.document, join(snapshot))
      for (const update of updates) Y.applyUpdate(this.document, update)
    })
    this.rows = updates.length
    if (this.rows > COMPACT_AFTER) this.compact()

    for (const stroke of this.strokes.values())
      this.last = Math.max(this.last, stroke.get("n") as number)
    // This runs before YServer tells the browsers. They must never know more than what's saved: if the server
    // restarted without it, they'd disagree about that stroke from then on.
    this.document.on("update", (update: Uint8Array) => {
      try {
        this.save(update)
      } catch (error) {
        console.error(error)
        this.ctx.abort("couldn't save") // start over from what's saved
      }
    })
  }

  /** Adds to the same row until it's full, as Cloudflare counts every row written or deleted. */
  private save(update: Uint8Array) {
    const { sql } = this.ctx.storage
    if (this.row && this.row.data.length < FULL_ROW) {
      this.row.data = Y.mergeUpdates([this.row.data, update])
      sql.exec(
        "UPDATE updates SET data = ? WHERE id = ?",
        this.row.data,
        this.row.id
      )
    } else {
      const { id } = sql
        .exec<{ id: number }>(
          "INSERT INTO updates (data) VALUES (?) RETURNING id",
          update
        )
        .one()
      this.row = { id, data: update }
      if (++this.rows > COMPACT_AFTER) this.compact()
    }
  }

  private compact() {
    const state = Y.encodeStateAsUpdate(this.document)
    const { sql } = this.ctx.storage
    this.ctx.storage.transactionSync(() => {
      sql.exec("DELETE FROM snapshot")
      for (let at = 0; at < state.length; at += CHUNK)
        sql.exec(
          "INSERT INTO snapshot (data) VALUES (?)",
          state.slice(at, at + CHUNK)
        )
      sql.exec("DELETE FROM updates")
    })
    this.row = undefined
    this.rows = 0
  }

  override isReadOnly() {
    return true
  }

  override async onMessage(connection: Connection, message: WSMessage) {
    // Besides our own requests, let only Yjs's sync messages in. The others share who's present, which we don't use.
    if (typeof message !== "string") {
      const [type] =
        message instanceof ArrayBuffer
          ? new Uint8Array(message, 0, Math.min(1, message.byteLength))
          : new Uint8Array(message.buffer, message.byteOffset, 1)
      if (type !== 0) return
    }
    const size =
      typeof message === "string" ? message.length : message.byteLength
    if (size > MAX_MESSAGE) return
    if (
      !this.allows(
        connection,
        typeof message === "string" ? "requests" : "syncs"
      )
    )
      return connection.close(1008, "too many messages")
    await super.onMessage(connection, message)
  }

  override onClose(
    connection: Connection,
    code: number,
    reason: string,
    wasClean: boolean
  ) {
    for (const kind of Object.keys(ALLOWED))
      this.spent.delete(`${kind} ${connection.id}`)
    return super.onClose(connection, code, reason, wasClean)
  }

  private allows(connection: Connection, kind: keyof typeof ALLOWED) {
    const { burst, rate } = ALLOWED[kind]
    const key = `${kind} ${connection.id}`
    const now = Date.now()
    const { amount, at } = this.spent.get(key) ?? { amount: 0, at: now }
    const spent = Math.max(0, amount - ((now - at) / 1000) * rate) + 1
    this.spent.set(key, { amount: spent, at: now })
    return spent <= burst
  }

  override async onCustomMessage(connection: Connection, message: string) {
    let request: BoardRequest
    try {
      request = JSON.parse(message)
    } catch {
      return
    }
    if (request?.type === "auth") return this.signIn(connection, request.token)
    const session = connection.state as Session | null
    if (!session) return
    if (!isCurrent(session)) return this.reply(connection, { type: "expired" })
    if (request?.type === "draw") {
      const kept = this.draw(session.author, request)
      if (!kept) this.reply(connection, { type: "refused", id: request.id })
    } else if (request?.type === "erase") this.erase(request.ids)
  }

  private async signIn(connection: Connection, token: unknown) {
    if (typeof token !== "string") return
    const { payload } = await jwtVerify(
      token,
      new TextEncoder().encode(this.env.WHITEBOARD_SECRET),
      {
        audience: TOKEN_AUDIENCE,
        algorithms: ["HS256"],
        requiredClaims: ["sub", "exp"]
      }
    ).catch(() => ({ payload: null }))
    if (!payload) return
    const author = payload.sub!
    const name = typeof payload.name === "string" ? payload.name : null
    connection.setState({ author, expires: payload.exp! * 1000 })

    const { sql } = this.ctx.storage
    const names = Object.fromEntries(
      sql
        .exec<{ id: string; name: string | null }>(
          "SELECT id, name FROM authors"
        )
        .toArray()
        .map((row) => [row.id, row.name])
    )
    if (names[author] !== name) {
      sql.exec(
        "INSERT OR REPLACE INTO authors (id, name) VALUES (?, ?)",
        author,
        name
      )
      names[author] = name
      for (const other of this.getConnections<Session>())
        if (other.id !== connection.id && isCurrent(other.state))
          this.reply(other, { type: "authors", names: { [author]: name } })
    }
    this.reply(connection, { type: "authors", you: author, names })
  }

  /** False if the stroke isn't on the board and won't be. */
  private draw(
    author: string,
    { id, color, from, points }: Extract<BoardRequest, { type: "draw" }>
  ) {
    if (
      typeof id !== "string" ||
      !/^[\w-]{8,40}$/.test(id) ||
      typeof color !== "string" ||
      !Object.hasOwn(COLORS, color) ||
      !Number.isSafeInteger(from) ||
      from < 0 ||
      from % 2 ||
      !Array.isArray(points) ||
      !points.length ||
      points.length % 2 ||
      from + points.length > MAX_COORDINATES ||
      !points.every(
        (v, i) =>
          Number.isSafeInteger(v) && v >= 0 && v <= (i % 2 ? HEIGHT : WIDTH)
      )
    )
      return true // not from our site, which won't know what to do with it
    return this.document.transact(() => {
      let stroke = this.strokes.get(id)
      if (!stroke) {
        // Yjs remembers the ids of what was erased. It may be sent again by someone who was offline since.
        const erased = this.strokes._map.has(id)
        if (erased || from || this.strokes.size >= MAX_STROKES) return false
        stroke = new Y.Map<unknown>([
          ["author", author],
          ["color", color],
          ["n", ++this.last],
          ["points", new Y.Array<number>()]
        ])
        this.strokes.set(id, stroke)
      } else if (stroke.get("author") !== author) return true
      const drawn = stroke.get("points") as Y.Array<number>
      if (from > drawn.length) return true
      const fresh = points.slice(drawn.length - from)
      if (fresh.length) drawn.push(fresh)
      return true
    })
  }

  /** As on the real board, anyone who can draw can also erase what others drew. */
  private erase(ids: unknown) {
    if (!Array.isArray(ids) || ids.length > MAX_STROKES) return
    this.document.transact(() => {
      for (const id of ids)
        if (typeof id === "string" && this.strokes.has(id))
          this.strokes.delete(id)
    })
  }

  private reply(connection: Connection, reply: Reply) {
    this.sendCustomMessage(connection, JSON.stringify(reply))
  }
}

function isCurrent(session: Session | null) {
  return !!session && session.expires > Date.now()
}

function join(parts: Uint8Array[]) {
  const whole = new Uint8Array(parts.reduce((sum, p) => sum + p.length, 0))
  let at = 0
  for (const part of parts) {
    whole.set(part, at)
    at += part.length
  }
  return whole
}

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname !== "/board")
      return new Response(null, { status: 404 })
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket")
      return new Response(null, { status: 426 })
    const { success } = await env.CONNECTIONS.limit({
      key: request.headers.get("CF-Connecting-IP") ?? ""
    })
    if (!success) return new Response(null, { status: 429 })
    return env.WHITEBOARD.getByName("lab").fetch(request)
  }
} satisfies ExportedHandler<Env>
