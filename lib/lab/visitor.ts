import { MathUtils, type PerspectiveCamera } from "three"
import cameraConfig from "@/config/camera.json"
import layout from "@/config/layout.json"
import type { Collider } from "./collider"
import { createTouchControls, LOOK } from "./touchControls"

const { pitchDeg, walkSpeed, stride, bob, breathing } = cameraConfig
const RUN = 1.7
const MAX_PITCH = MathUtils.degToRad(85)
const MOUSE = 0.0022 // radians per pixel while the pointer is locked
const MAX_JUMP = 150 // some browsers report one huge mouse move after locking
const RETRY = 1300 // ms between asking for the pointer
const GLIDE = 0.7 // seconds to get somewhere we're sent
const AXES: Record<string, [right: number, forward: number]> = {
  KeyW: [0, 1],
  KeyS: [0, -1],
  KeyA: [-1, 0],
  KeyD: [1, 0],
  ArrowUp: [0, 1],
  ArrowDown: [0, -1],
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0]
}

/** How the visitor is walking: with the pointer locked, with on-screen controls, or not yet. */
export type Walking = "mouse" | "touch" | null

/** Where the eyes are, and which way they look, in radians. */
export interface Pose {
  x: number
  y: number
  z: number
  yaw: number
  pitch: number
}

interface Controls {
  canvas: HTMLCanvasElement
  /** The on-screen joystick. */
  stick: HTMLElement
  onWalk(walking: Walking): void
  onObjectClick?(event: MouseEvent, walking: Walking): boolean
  /** Instead of at the door. */
  start?: { x: number; z: number; yawDeg: number; pitchDeg: number }
}

/** Where the visitor stands and looks. Walks with the keyboard or two thumbs; at rest, breathes: a tiny move forward
 *  and up, and back. Reads cameraConfig every frame, so the debug panel can change it live. */
export function createVisitor(
  camera: PerspectiveCamera,
  collider: Collider,
  {
    canvas,
    stick,
    onWalk,
    onObjectClick,
    start = { ...layout.spawn, pitchDeg }
  }: Controls
) {
  const still = matchMedia("(prefers-reduced-motion: reduce)")
  const listeners = new AbortController()
  const { signal } = listeners
  const at = { x: start.x, z: start.z }
  const velocity = { x: 0, z: 0 }
  const held = new Set<string>()
  let yaw = MathUtils.degToRad(start.yawDeg)
  let pitch = MathUtils.degToRad(start.pitchDeg)
  let calm = 1 // 1 at rest, 0 while walking
  let steps = 0 // steps walked so far; each whole number is a footfall
  let breaths = 0 // how far through the current breath, 0 to 1
  let bobbing = 0 // 0 at rest, 1 at walking speed
  let walking: Walking = null
  let post: {
    from: Pose
    at(): Pose
    arrived: number // 0 to 1
    onEscape(): void
  } | null = null
  // decides how to walk; before anything is pressed, go by the device
  let pointer = matchMedia("(pointer: coarse)").matches ? "touch" : "mouse"

  const look = (dx: number, dy: number) => {
    yaw = (yaw + dx) % (Math.PI * 2)
    pitch = MathUtils.clamp(pitch + dy, -MAX_PITCH, MAX_PITCH)
  }
  const touch = createTouchControls(canvas, stick, look, signal)
  const walk = (how: Walking) => {
    if (how === walking) return
    walking = how
    touch.active = how === "touch"
    onWalk(how)
  }
  // Walking with the mouse, but the browser hasn't locked the pointer yet. Everything works meanwhile, except that the
  // mouse stops at the edge of the screen.
  let loose = false
  let clicked = false // since then, and it still isn't locked
  let retry: ReturnType<typeof setTimeout> | undefined
  const locked = () => document.pointerLockElement === canvas
  const lock = () => {
    clearTimeout(retry)
    if (held.has("Escape")) return // while it's down it would unlock it again; letting go asks
    void Promise.resolve(canvas.requestPointerLock()).catch(() => {}) // see pointerlockerror
  }
  const enter = () => {
    // phones have no pointer lock
    if (pointer !== "mouse" || !("requestPointerLock" in canvas))
      return walk("touch")
    loose = true
    clicked = false
    walk("mouse")
    lock()
  }
  const leave = () => {
    clearTimeout(retry)
    loose = false
    if (locked()) document.exitPointerLock()
    else walk(null)
  }
  document.addEventListener(
    "pointerlockchange",
    () => {
      if (!locked()) {
        if (!loose) walk(null)
      } else if (loose) loose = false
      else document.exitPointerLock() // we left while it was being locked
    },
    { signal }
  )
  // Refused for about a second after Esc unlocked it, or if they haven't clicked in a while. The next step or click asks
  // again too.
  document.addEventListener(
    "pointerlockerror",
    () => {
      clearTimeout(retry)
      if (loose) retry = setTimeout(lock, RETRY)
    },
    { signal }
  )
  addEventListener("pointerdown", (e) => (pointer = e.pointerType), {
    signal,
    capture: true
  })

  /** Go somewhere and stay there, with the pointer free, until `release`. `at` is asked every frame, as it can depend
   *  on the shape of the window. */
  const hold = (at: () => Pose, onEscape: () => void) => {
    leave()
    drag = null
    velocity.x = velocity.z = bobbing = breaths = 0
    calm = 1
    const { x, y, z } = camera.position
    // turn the short way around
    const to = at().yaw
    const turn = MathUtils.euclideanModulo(yaw - to + Math.PI, Math.PI * 2)
    const from = { x, y, z, yaw: to + turn - Math.PI, pitch }
    post = { from, at, arrived: still.matches ? 1 : 0, onEscape }
  }
  const release = () => {
    if (!post) return
    // even if we aren't there yet, as we may be passing over a desk
    const { x, z, ...facing } = post.at()
    Object.assign(at, { x, z })
    ;({ yaw, pitch } = facing)
    post = null
  }

  // before walking, a finger looks around as it does while walking; a mouse pulls the picture along
  let drag: { id: number; x: number; y: number } | null = null
  let dragged = 0
  canvas.addEventListener(
    "pointerdown",
    (e) => {
      if (!e.isPrimary) return
      if (post) {
        dragged = Infinity // not a click, even if it ends after we're released
        return
      }
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY }
      dragged = 0
      if (!walking) canvas.setPointerCapture(e.pointerId)
    },
    { signal }
  )
  canvas.addEventListener(
    "pointermove",
    (e) => {
      if (walking === "mouse") {
        const [dx, dy] = [e.movementX, e.movementY].map((v) =>
          MathUtils.clamp(v, -MAX_JUMP, MAX_JUMP)
        )
        if (drag?.id === e.pointerId) dragged += Math.abs(dx) + Math.abs(dy)
        look(-dx * MOUSE, -dy * MOUSE)
      } else if (drag?.id === e.pointerId) {
        const [dx, dy] = [e.clientX - drag.x, e.clientY - drag.y]
        dragged += Math.abs(dx) + Math.abs(dy)
        drag.x = e.clientX
        drag.y = e.clientY
        if (walking) return // the touch controls already handled this drag
        const perPixel = MathUtils.degToRad(camera.fov) / canvas.clientHeight
        if (e.pointerType === "mouse") look(dx * perPixel, dy * perPixel)
        else look(-dx * LOOK, -dy * LOOK)
      }
    },
    { signal }
  )
  for (const type of ["pointerup", "pointercancel"] as const)
    canvas.addEventListener(
      type,
      (event) => {
        if (drag?.id === event.pointerId) drag = null
      },
      { signal }
    )
  canvas.addEventListener(
    "click",
    (event) => {
      if (post || dragged >= 6) return
      if (loose) {
        lock()
        // If a click doesn't do it, the browser may never allow it. Don't let that keep them from clicking objects.
        if (!clicked) {
          clicked = true
          return
        }
      }
      if (onObjectClick?.(event, walking)) return
      if (!walking) enter()
    },
    { signal }
  )

  addEventListener(
    "keydown",
    (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return
      held.add(e.code)
      // the browser does this itself for a locked pointer
      if (e.code === "Escape" && !e.repeat) {
        if (post) post.onEscape()
        else leave()
      }
      if (e.code in AXES) {
        e.preventDefault()
        if (loose && !e.repeat) lock()
      }
    },
    { signal }
  )
  addEventListener(
    "keyup",
    (e) => {
      held.delete(e.code)
      if (e.code === "Escape" && loose) lock()
      if (e.key === "Meta") held.clear() // macOS swallows the keyup of keys released during a shortcut
    },
    { signal }
  )
  addEventListener(
    "blur",
    () => {
      held.clear()
      if (loose) leave() // as the browser does for a locked pointer
    },
    { signal }
  )

  camera.rotation.order = "YXZ"
  return {
    enter,
    leave,
    hold,
    release,
    /** Where we were sent. */
    get arrived() {
      return post?.arrived === 1
    },
    get walking() {
      return walking
    },
    at,
    get headingDeg() {
      return Math.round(
        MathUtils.euclideanModulo(-MathUtils.radToDeg(yaw), 360)
      )
    },
    update(delta: number) {
      const dt = Math.min(delta, 0.1)
      if (post) {
        const { from } = post
        const to = post.at()
        post.arrived = Math.min(1, post.arrived + dt / GLIDE)
        const t = MathUtils.smootherstep(post.arrived, 0, 1)
        at.x = MathUtils.lerp(from.x, to.x, t)
        at.z = MathUtils.lerp(from.z, to.z, t)
        yaw = MathUtils.lerp(from.yaw, to.yaw, t)
        pitch = MathUtils.lerp(from.pitch, to.pitch, t)
        camera.rotation.set(pitch, yaw, 0)
        camera.position.set(at.x, MathUtils.lerp(from.y, to.y, t), at.z)
        return
      }
      let { right, forward } = touch.move
      if (walking)
        for (const code of held) {
          right += AXES[code]?.[0] ?? 0
          forward += AXES[code]?.[1] ?? 0
        }
      const length = Math.max(1, Math.hypot(right, forward)) // the stick can be pushed part-way
      const speed =
        walkSpeed *
        strideToward(right, forward) *
        (held.has("ShiftLeft") || held.has("ShiftRight") ? RUN : 1)
      const [sin, cos] = [Math.sin(yaw), Math.cos(yaw)]
      const ease = 1 - Math.exp(-dt * 10)
      velocity.x +=
        (((right * cos - forward * sin) / length) * speed - velocity.x) * ease
      velocity.z +=
        (((-right * sin - forward * cos) / length) * speed - velocity.z) * ease
      const moving = Math.hypot(velocity.x, velocity.z) > 0.02
      const { x, z } = at
      if (moving) collider.move(at, velocity.x * dt, velocity.z * dt)

      // driven by the ground actually covered, so walking into a wall does not bob; faster means longer steps too
      const pace = dt > 0 ? Math.hypot(at.x - x, at.z - z) / dt / walkSpeed : 0
      const reach = strideToward(
        velocity.x * cos - velocity.z * sin,
        -velocity.x * sin - velocity.z * cos
      )
      steps +=
        (pace * walkSpeed * dt) /
        (bob.stepLength * reach * Math.sqrt(Math.max(1, pace / reach)))
      bobbing +=
        ((still.matches ? 0 : Math.min(pace, 1.25)) - bobbing) *
        (1 - Math.exp(-dt * 8))
      // as in Minecraft: the head swings to one side per step and bounces off every footfall
      const swing = Math.sin(steps * Math.PI) * bobbing
      const bounce = Math.abs(swing)
      const sway = swing * bob.sway

      calm +=
        ((moving ? 0 : 1) - calm) * (1 - Math.exp(-dt * (moving ? 6 : 1.5)))
      breaths = (breaths + dt / breathing.periodSeconds) % 1
      const breath = still.matches
        ? 0
        : (calm * (1 - Math.cos(breaths * Math.PI * 2))) / 2
      camera.rotation.set(
        pitch - MathUtils.degToRad(bounce * bob.nodDeg),
        yaw,
        -MathUtils.degToRad(swing * bob.rollDeg)
      )
      camera.position.set(
        at.x - sin * breath * breathing.forward + cos * sway,
        cameraConfig.eyeHeight + breath * breathing.rise + bounce * bob.rise,
        at.z - cos * breath * breathing.forward - sin * sway
      )
    },
    dispose() {
      listeners.abort()
      clearTimeout(retry)
      if (locked()) document.exitPointerLock()
    }
  }
}

/** Steps are shorter, and so slower, sideways and backward. 1 is straight ahead; diagonals fall in between. */
function strideToward(right: number, forward: number) {
  const length = Math.hypot(right, forward)
  if (!length) return 1
  const ahead = forward < 0 ? stride.backward : 1
  return length / Math.hypot(right / stride.sideways, forward / ahead)
}

function isTyping(target: EventTarget | null) {
  if (target instanceof HTMLInputElement)
    return (
      !target.readOnly && !["checkbox", "range", "button"].includes(target.type)
    )
  return (
    target instanceof HTMLSelectElement || target instanceof HTMLTextAreaElement
  )
}
