import {
  Box3,
  MathUtils,
  Matrix4,
  Mesh,
  Raycaster,
  Vector2,
  Vector3,
  type PerspectiveCamera
} from "three"
import { acceleratedRaycast, MeshBVH } from "three-mesh-bvh"
import type { Lab } from "./loadLab"
import type { Walking } from "./visitor"

type Edge = "top" | "right" | "left" | "bottom"

/** Pick the frontmost surface after rendering, using the same camera and geometry as the glow. */
export function createObjectInteractions(
  lab: Lab,
  camera: PerspectiveCamera,
  canvas: HTMLCanvasElement,
  tooltip: HTMLElement,
  signal: AbortSignal
) {
  // Include the scan so a desk can hide an object. Both speakers share one geometry.
  lab.root.traverse((node) => {
    if (!(node instanceof Mesh)) return
    const { geometry } = node
    geometry.boundsTree ??= new MeshBVH(geometry, { indirect: true })
    node.raycast = acceleratedRaycast
  })
  const ray = new Raycaster()
  ray.firstHitOnly = true
  ray.near = camera.near
  ray.far = camera.far
  const aim = new Vector2()
  const pointAt = (event: MouseEvent) => {
    aim.set(
      (2 * event.offsetX) / canvas.clientWidth - 1,
      1 - (2 * event.offsetY) / canvas.clientHeight
    )
  }
  const pick = () => {
    ray.setFromCamera(aim, camera)
    const mesh = ray.intersectObject(lab.root)[0]?.object
    if (!(mesh instanceof Mesh)) return
    const settings = lab.glowingObjects.get(mesh)
    if (settings) return { mesh, settings }
  }
  const projection = new Matrix4()
  const bounds = new Box3()
  const point = new Vector3()
  let edge: Edge | undefined
  let hovering = false
  let current: ReturnType<typeof pick> // what the tooltip is showing, for the keyboard
  const clear = () => {
    hovering = false
    current = undefined // don't wait a frame, or for one that never comes
  }
  const track = (event: PointerEvent) => {
    hovering = event.pointerType !== "touch" && !event.buttons
    if (hovering) pointAt(event)
  }
  canvas.addEventListener("pointermove", track, { signal })
  canvas.addEventListener("pointerup", track, { signal })
  // The render loop stops with the context, so nothing would pick again.
  for (const type of [
    "pointerleave",
    "pointerdown",
    "pointercancel",
    "webglcontextlost"
  ] as const)
    canvas.addEventListener(type, clear, { signal })
  window.addEventListener("blur", clear, { signal })
  window.addEventListener("resize", clear, { signal })

  const open = ({ settings }: NonNullable<ReturnType<typeof pick>>) => {
    if (settings.href)
      window.open(settings.href, "_blank", "noopener,noreferrer")
  }

  // Safari doesn't count clicks as user gestures while the pointer is locked, so it blocks their
  // new tabs. Unlock on press instead: by the release the pointer is free, and that does count.
  let pressed: ReturnType<typeof pick>
  window.addEventListener(
    "pointerdown",
    (event) => {
      pressed = undefined
      if (event.button || document.pointerLockElement !== canvas) return
      aim.set(0, 0)
      const target = pick()
      if (!target?.settings.href) return
      pressed = target
      document.exitPointerLock()
    },
    { signal }
  )
  // On the window: the walk button is back by now, and may be under the pointer.
  window.addEventListener(
    "pointerup",
    () => {
      if (pressed) open(pressed)
    },
    { signal }
  )

  // Pick again on click: taps have no hover, and the camera can move between frames.
  const activate = (event: MouseEvent, walking: Walking) => {
    if (pressed) return true // already opened on release
    if (walking === "mouse") aim.set(0, 0)
    else pointAt(event)
    const target = pick()
    if (!target) return false
    open(target)
    // Placeholder actions also consume the click so it doesn't start walking.
    return true
  }

  // Space or Enter opens whatever the tooltip is showing, hovered or centered while walking.
  window.addEventListener(
    "keydown",
    (event) => {
      if (!["Space", "Enter", "NumpadEnter"].includes(event.code)) return
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return
      if (!current || isControl(event.target)) return
      event.preventDefault()
      open(current)
    },
    { signal }
  )

  const update = (walking: Walking) => {
    if (walking) {
      hovering = false
      aim.set(0, 0)
    }

    const target = walking || hovering ? pick() : undefined
    current = target
    const cursor = hovering && target?.settings.href ? "pointer" : ""
    if (canvas.style.cursor !== cursor) canvas.style.cursor = cursor
    if (!target) {
      if (tooltip.textContent) tooltip.textContent = ""
      return
    }
    const { mesh, settings } = target

    // Project only the hovered mesh. Its silhouette moves even when the pointer is still.
    projection.multiplyMatrices(
      camera.projectionMatrix,
      camera.matrixWorldInverse
    )
    projection.multiply(mesh.matrixWorld)
    const vertices = mesh.geometry.getAttribute("position")
    bounds.makeEmpty()
    for (let i = 0; i < vertices.count; i++) {
      point.fromBufferAttribute(vertices, i).applyMatrix4(projection)
      if (point.z >= -1 && point.z <= 1) bounds.expandByPoint(point)
    }
    const label = settings.href
      ? settings.label
      : `${settings.label} •\u00a0soon`
    if (tooltip.textContent !== label) {
      tooltip.textContent = label
      tooltip.toggleAttribute("data-soon", !settings.href)
      edge = undefined
    }
    edge = placeTooltip(bounds, canvas, tooltip, edge, walking)
  }
  return { update, activate }
}

/** Focused controls keep Space and Enter for themselves, e.g. the debug panel. */
function isControl(target: EventTarget | null) {
  return (
    target instanceof Element &&
    !!target.closest(
      "button, a[href], input, select, textarea, [contenteditable]"
    )
  )
}

/** Keep the label beside the visible part of the object, inside Safari's usable viewport. */
function placeTooltip(
  bounds: Box3,
  canvas: HTMLCanvasElement,
  tooltip: HTMLElement,
  previous: Edge | undefined,
  walking: Walking
) {
  const gap = 12
  const view = canvas.getBoundingClientRect()
  const screen = tooltip.parentElement!.getBoundingClientRect()
  const { width, height } = screen
  const w = tooltip.offsetWidth
  const h = tooltip.offsetHeight
  const x = (n: number) =>
    MathUtils.clamp(
      view.left - screen.left + ((n + 1) * view.width) / 2,
      0,
      width
    )
  const y = (n: number) =>
    MathUtils.clamp(
      view.top - screen.top + ((1 - n) * view.height) / 2,
      0,
      height
    )
  const left = x(bounds.min.x)
  const right = x(bounds.max.x)
  const top = y(bounds.max.y)
  const bottom = y(bounds.min.y)
  // Leave room for the touch stop button or the click-to-walk prompt.
  const minY = walking === "touch" ? 2 * h + gap : gap
  const maxY = height - h - (walking ? gap : 2 * h + gap)
  const fits = {
    top: top - h - gap >= minY,
    right: right + w + 2 * gap <= width,
    left: left >= w + 2 * gap,
    bottom: bottom + gap <= maxY
  }
  // Keep the same edge while it fits so head bob doesn't flip the label back and forth.
  const edge =
    previous && fits[previous]
      ? previous
      : (["top", "right", "left", "bottom"] as const).find((side) => fits[side])
  let tx = (left + right - w) / 2
  let ty = (top + bottom - h) / 2
  if (edge === "top") ty = top - h - gap
  else if (edge === "right") tx = right + gap
  else if (edge === "left") tx = left - w - gap
  else if (edge === "bottom") ty = bottom + gap
  else ty = top + gap // e.g. up close, the whiteboard can fill the screen
  tx = MathUtils.clamp(tx, gap, width - w - gap)
  ty = MathUtils.clamp(ty, minY, maxY)
  tooltip.style.translate = `${Math.round(tx)}px ${Math.round(ty)}px`
  return edge
}
