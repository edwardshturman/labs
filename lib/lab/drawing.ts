import {
  MathUtils,
  Matrix4,
  Raycaster,
  Vector2,
  Vector3,
  type PerspectiveCamera
} from "three"
import cameraConfig from "@/config/camera.json"
import type { Board } from "@/lib/whiteboard/board"
import {
  HEIGHT,
  MARKER,
  WIDTH,
  type Color,
  type Tool
} from "@/lib/whiteboard/protocol"
import type { createVisitor, Pose } from "./visitor"
import type { Glass } from "./whiteboardGlass"
import { THICKNESS } from "./whiteboardInk"
import type { createWhiteboardTray } from "./whiteboardTray"

const STEP = 6 // how far the pointer moves before it adds a point, on the board
const REACH = (THICKNESS - MARKER) / 2 // strokes look thicker than they are
const BELOW_GLASS = 0.04 // metres of tray
// kept free around the board, in px: the hint is at the bottom
const MARGIN = { top: 28, bottom: 76, sides: 6 }
const CLOSEST = 1.1 // metres
const FARTHEST = 4.2 // the desks behind us
const THINNEST = 14 // px, for a marker
const SLOP = { mouse: 6, touch: 22 } // px around a marker that still pick it up

type Point = { x: number; y: number }
type Pointer = Point & { touch: boolean }
type Held = { pointerId: number; at: Point } & (
  { tool: "eraser" } | { tool: Color; id: string }
)

/** What's in the visitor's hand while they're at the board. */
export type Drawing = { tool: Tool | null }

interface Setup {
  canvas: HTMLCanvasElement
  camera: PerspectiveCamera
  tooltip: HTMLElement
  visitor: ReturnType<typeof createVisitor>
  board: Board
  glass: Glass
  tray: ReturnType<typeof createWhiteboardTray>
  /** Null once they've left the board. */
  onDraw(drawing: Drawing | null): void
  signal: AbortSignal
}

/** Drawing on the whiteboard: stand in front of it with the pointer free, pick a marker from the tray, and draw. */
export function createDrawing({
  canvas,
  camera,
  tooltip,
  visitor,
  board,
  glass,
  tray,
  onDraw,
  signal
}: Setup) {
  let active = false
  let tool: Tool | null = null
  let held: Held | null = null // while pressed
  let pointer: Pointer | null = null

  const canUse = (tool: Tool) =>
    board.status === "drawing" || (tool === "eraser" && board.status === "full")
  const pick = (next: Tool | null) => {
    tool = next
    onDraw({ tool })
  }

  // The pointer, in metres from the bottom left of the glass, or of a plane `z` in front of it.
  const ray = new Raycaster()
  const aim = new Vector2()
  const toGlass = new Matrix4().copy(glass.group.matrixWorld).invert()
  const locate = ({ x, y }: Point, z = 0) => {
    const box = canvas.getBoundingClientRect()
    aim.set(
      (2 * (x - box.left)) / box.width - 1,
      1 - (2 * (y - box.top)) / box.height
    )
    ray.setFromCamera(aim, camera)
    const { origin, direction } = ray.ray.applyMatrix4(toGlass)
    return origin.addScaledVector(direction, (z - origin.z) / direction.z)
  }
  const isOnGlass = ({ x, y }: Point) =>
    x >= 0 && x <= glass.width && y >= 0 && y <= glass.height
  const toBoard = ({ x, y }: Point) => ({
    x: Math.round(MathUtils.clamp(x / glass.width, 0, 1) * WIDTH),
    y: Math.round(MathUtils.clamp(1 - y / glass.height, 0, 1) * HEIGHT)
  })
  /** At the board, in metres. */
  const pixel = () =>
    (2 *
      camera.position.distanceTo(glass.group.position) *
      Math.tan(MathUtils.degToRad(camera.fov / 2))) /
    canvas.clientHeight
  const slopOf = ({ touch }: Pointer) =>
    (touch ? SLOP.touch : SLOP.mouse) * pixel()
  const toolAt = (point: Pointer) => {
    const { x, y } = locate(point, tray.middle)
    const found = tray.toolAt(x, y, slopOf(point))
    return found && canUse(found) ? found : undefined
  }
  /** Anywhere on the tray will do to put back what's in hand. */
  const canPutBack = (point: Pointer) => {
    if (!tool) return false
    const glassY = locate(point).y
    const { x, y } = locate(point, tray.front)
    return tray.isOver(glassY, x, y, slopOf(point))
  }

  const eraseAt = (points: Point[]) => {
    const ids = new Set<string>()
    for (const { x, y } of points) {
      const stroke = board.strokeAt(x, y, MARKER / 2)
      if (stroke) ids.add(stroke.id)
    }
    board.erase([...ids])
  }

  /** E.g. the mouse, while a finger is drawing. */
  const isOther = (event: PointerEvent) =>
    !!held && held.pointerId !== event.pointerId

  const down = (event: PointerEvent) => {
    if (!active || held || event.button || !event.isPrimary) return
    pointer = toPointer(event)
    if (!visitor.arrived) return
    const found = toolAt(pointer)
    if (found) return pick(found === tool ? null : found) // or put it back
    if (canPutBack(pointer)) return pick(null)
    const on = locate(pointer)
    if (!tool || !canUse(tool) || !isOnGlass(on)) return
    const { pointerId } = event
    canvas.setPointerCapture(pointerId)
    const at = toBoard(on)
    if (tool === "eraser") {
      held = { tool, pointerId, at }
      eraseAt([at])
    } else held = { tool, pointerId, id: board.begin(tool, at.x, at.y), at }
  }

  const move = (event: PointerEvent) => {
    if (!active || !event.isPrimary || isOther(event)) return
    if (held || event.pointerType !== "touch") pointer = toPointer(event)
    if (!held) return
    // the browser groups fast movement into one event
    const steps = event.getCoalescedEvents?.() ?? []
    for (const step of steps.length ? steps : [event]) {
      const at = toBoard(locate(toPointer(step)))
      const from = held.at
      const far = Math.hypot(at.x - from.x, at.y - from.y)
      if (far < STEP) continue
      if (held.tool === "eraser") {
        // don't jump over strokes between two events
        const parts = Math.ceil(far / MARKER)
        eraseAt(
          Array.from({ length: parts }, (_, i) => ({
            x: from.x + ((at.x - from.x) * (i + 1)) / parts,
            y: from.y + ((at.y - from.y) * (i + 1)) / parts
          }))
        )
      } else if (!board.extend(held.id, at.x, at.y)) {
        board.end(held.id)
        if (board.status !== "drawing") {
          held = null
          return
        }
        held.id = board.begin(held.tool, from.x, from.y)
        board.extend(held.id, at.x, at.y)
      }
      held.at = at
    }
  }

  const letGo = () => {
    if (held && held.tool !== "eraser") board.end(held.id)
    held = null
  }
  const up = (event: PointerEvent) => {
    if (!active || !event.isPrimary || isOther(event)) return
    // a finger that's gone doesn't point at anything, but a tap can ask who drew something
    if (held && event.pointerType === "touch") pointer = null
    letGo()
  }
  canvas.addEventListener("pointerdown", down, { signal })
  canvas.addEventListener("pointermove", move, { signal })
  canvas.addEventListener("pointerup", up, { signal })
  canvas.addEventListener("pointercancel", up, { signal })
  canvas.addEventListener("lostpointercapture", up, { signal })
  canvas.addEventListener(
    "pointerleave",
    (event) => {
      if (!held && event.pointerType !== "touch") pointer = null
    },
    { signal }
  )

  /** As close as the whole board and its tray fit in view. */
  const pose = (): Pose => {
    const { group, width, height } = glass
    const middle = new Vector3(width / 2, 0, 0).applyMatrix4(group.matrixWorld)
    const out = new Vector3(0, 0, 1).transformDirection(group.matrixWorld)
    const eye = cameraConfig.eyeHeight
    const view = canvas.getBoundingClientRect()
    const screen = tooltip.parentElement!.getBoundingClientRect() // without what Safari's controls cover
    const tan = Math.tan(MathUtils.degToRad(camera.fov / 2))
    // where the board can be on screen, from -1 to 1
    const high = 1 - (2 * (screen.top - view.top + MARGIN.top)) / view.height
    const low =
      (2 * (view.bottom - screen.bottom + MARGIN.bottom)) / view.height - 1
    const wide = 1 - (2 * MARGIN.sides) / view.width
    let away = CLOSEST
    let pitch = 0
    for (; away < FARTHEST; away += 0.02) {
      const top = Math.atan2(middle.y + height - eye, away)
      const bottom = Math.atan2(middle.y - BELOW_GLASS - eye, away)
      pitch = Math.min((top + bottom) / 2, bottom - Math.atan(low * tan))
      const nearest = Math.min(
        ...[top, bottom].map(
          (angle) => (away * Math.cos(angle - pitch)) / Math.cos(angle)
        )
      )
      if (
        Math.tan(top - pitch) <= high * tan &&
        width / 2 <= wide * nearest * tan * camera.aspect
      )
        break
    }
    return {
      x: middle.x + out.x * away,
      y: eye,
      z: middle.z + out.z * away,
      yaw: Math.atan2(out.x, out.z),
      pitch
    }
  }

  const stop = () => {
    if (!active) return
    letGo()
    active = false
    tool = pointer = null
    canvas.style.cursor = tooltip.textContent = ""
    visitor.release()
    onDraw(null)
  }
  /** Back to walking. */
  const finish = () => {
    stop()
    visitor.enter()
  }

  const tip = new Vector3()
  return {
    get active() {
      return active
    },
    start() {
      if (active) return
      active = true
      tooltip.textContent = canvas.style.cursor = ""
      visitor.hold(pose, finish)
      onDraw({ tool })
    },
    stop,
    finish,
    update(delta: number) {
      if (tool && board.status === "watching") pick(null)
      // while walking, they glow along with the board
      tray.setGlow((tool) => !active || canUse(tool))
      const thinnest = active && visitor.arrived ? THINNEST * pixel() : 0
      if (!active || !visitor.arrived || !pointer)
        return tray.update(delta, tool, null, thinnest)

      const found = held ? undefined : toolAt(pointer)
      tip.copy(locate(pointer))
      const onGlass = !found && (!!held || isOnGlass(tip))
      tip.x = MathUtils.clamp(tip.x, 0, glass.width)
      tip.y = MathUtils.clamp(tip.y, 0, glass.height)
      const inHand = onGlass && !!tool && canUse(tool)
      tray.update(delta, tool, inHand ? tip : null, thinnest)

      const canClick = found || (!held && canPutBack(pointer))
      const cursor = canClick ? "pointer" : inHand ? "crosshair" : ""
      if (canvas.style.cursor !== cursor) canvas.style.cursor = cursor
      const at = toBoard(tip)
      const stroke =
        onGlass && !held ? board.strokeAt(at.x, at.y, REACH) : undefined
      const label = found
        ? nameOf(found)
        : ((stroke && board.authorOf(stroke)) ?? "")
      if (tooltip.textContent !== label) tooltip.textContent = label
      if (!label) return
      tooltip.removeAttribute("data-soon")
      const screen = tooltip.parentElement!.getBoundingClientRect()
      const [w, h, gap] = [tooltip.offsetWidth, tooltip.offsetHeight, 14]
      const x = pointer.x - screen.left - w / 2
      const above = pointer.y - screen.top - h - gap
      const y = above < gap ? above + h + 3 * gap : above
      tooltip.style.translate = `${Math.round(MathUtils.clamp(x, gap, screen.width - w - gap))}px ${Math.round(y)}px`
    }
  }
}

export function nameOf(tool: Tool) {
  return tool === "eraser" ? tool : `${tool} marker`
}

function toPointer({ clientX, clientY, pointerType }: PointerEvent) {
  return { x: clientX, y: clientY, touch: pointerType === "touch" }
}
