import {
  BoxGeometry,
  Color,
  CustomBlending,
  CylinderGeometry,
  Float32BufferAttribute,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  OneFactor,
  Quaternion,
  Vector3,
  ZeroFactor,
  type BufferGeometry
} from "three"
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js"
import { COLORS, type Tool } from "@/lib/whiteboard/protocol"
import type { Glass } from "./whiteboardGlass"
import { createTrayTexture, TOP } from "./whiteboardTrayTexture"

// Measured on the photo of the board, in metres from the bottom left of its glass.
const TRAY = { left: 0.285, right: 1.494, height: 0.034, depth: 0.062 }
const SLOTS: Record<Tool, { x: number; flipped?: boolean }> = {
  green: { x: 0.482 },
  black: { x: 0.64, flipped: true }, // its cap is on the right
  blue: { x: 0.773 },
  red: { x: 0.921 },
  eraser: { x: 1.092 }
}
const LENGTH = 0.124
const THICKNESS = 0.032 // twice the real one, or the ASCII filter loses it
const FATTEST = 2.2 // times that
const ERASER = { width: 0.128, height: 0.054, depth: 0.034 }
const OUT = 0.034 // from the glass to the middle of a marker
const RAISED = 0.045 // how far the one in use floats over the tray

/** How it's held: cap end on the glass, the rest toward the bottom right and the room. */
const HELD = new Quaternion().setFromUnitVectors(
  new Vector3(1, 0, 0),
  new Vector3(0.62, -0.6, 0.5).normalize()
)
const FLIPPED = new Quaternion().setFromAxisAngle(new Vector3(0, 0, 1), Math.PI)
const UPRIGHT = new Quaternion()

export const tools = Object.keys(SLOTS) as Tool[]

/**
 * The tray under the whiteboard, with its markers and eraser. The scan has them too, but too blurry to pick from, so
 * these cover it up.
 */
export function createWhiteboardTray({ group }: Glass) {
  // Drawn after the lab, and leaves the scene's alpha alone: it marks what glows.
  const quiet = new MeshBasicMaterial({
    vertexColors: true,
    blending: CustomBlending,
    blendSrc: OneFactor,
    blendDst: ZeroFactor,
    blendSrcAlpha: ZeroFactor,
    blendDstAlpha: OneFactor
  })
  const glowing = quiet.clone()
  glowing.blendSrcAlpha = OneFactor
  glowing.blendDstAlpha = ZeroFactor

  const metal = quiet.clone()
  metal.vertexColors = false
  metal.map = createTrayTexture()

  const add = (geometry: BufferGeometry, material = quiet) => {
    const mesh = new Mesh(geometry, material)
    mesh.renderOrder = 1
    group.add(mesh)
    return mesh
  }
  const shelf = add(tray(), metal)

  const meshes = tools.map((tool) => {
    const mesh = add(tool === "eraser" ? eraser() : marker(COLORS[tool]))
    return { tool, mesh, raised: 0, held: 0 }
  })
  let fatness = 1
  const rest = new Vector3()
  const tip = new Vector3()
  const place = () => {
    for (const { tool, mesh, raised, held } of meshes) {
      const { x, flipped } = SLOTS[tool]
      if (tool === "eraser") rest.set(x, ERASER.height / 2, 0.004)
      else {
        const start = x + (flipped ? LENGTH : -LENGTH) / 2
        rest.set(start, (THICKNESS / 2) * fatness, OUT)
        mesh.scale.set(1, fatness, fatness)
      }
      rest.y += raised * RAISED * fatness
      mesh.position.lerpVectors(rest, tip, held)
      mesh.quaternion.slerpQuaternions(
        flipped ? FLIPPED : UPRIGHT,
        tool === "eraser" ? UPRIGHT : HELD,
        held
      )
    }
  }
  place()

  return {
    /** How far the markers are from the glass. */
    middle: OUT,
    front: TRAY.depth,
    /** Mark what can be picked up. */
    setGlow(glows: (tool: Tool) => boolean) {
      for (const { tool, mesh } of meshes)
        mesh.material = glows(tool) ? glowing : quiet
    },
    /** What's at a point on the glass or below it, give or take `slop` metres. */
    toolAt(x: number, y: number, slop: number): Tool | undefined {
      let nearest: Tool | undefined
      let least = slop
      for (const tool of tools) {
        const [w, h] =
          tool === "eraser"
            ? [ERASER.width, ERASER.height]
            : [LENGTH, THICKNESS * fatness]
        const away = Math.hypot(
          Math.max(0, Math.abs(x - SLOTS[tool].x) - w / 2),
          // leave room to draw right above them
          Math.max(0, 4 * (y - h), -TRAY.height - y)
        )
        if (away > least || (away === least && nearest)) continue
        nearest = tool
        least = away
      }
      return nearest
    },
    /** Whether something is over the tray, from where it is on the glass and at the tray's `front`. */
    isOver(glassY: number, x: number, y: number, slop: number) {
      const { left, right, height } = TRAY
      return (
        glassY < 0 && y > -height - slop && x > left - slop && x < right + slop
      )
    },
    /**
     * `at` is where on the glass the tool in use is held, if it is. Markers get no thinner than `thinnest`, in metres,
     * or their colors are lost on small screens.
     */
    update(
      delta: number,
      using: Tool | null,
      at: Vector3 | null,
      thinnest: number
    ) {
      if (at) tip.copy(at)
      const ease = 1 - Math.exp(-delta * 18)
      const fat = MathUtils.clamp(thinnest / THICKNESS, 1, FATTEST)
      fatness += (fat - fatness) * ease
      for (const item of meshes) {
        const inUse = item.tool === using
        item.raised += ((inUse ? 1 : 0) - item.raised) * ease
        item.held += ((inUse && at ? 1 : 0) - item.held) * ease
      }
      place()
    },
    dispose() {
      shelf.geometry.dispose()
      metal.map?.dispose()
      metal.dispose()
      for (const { mesh } of meshes) mesh.geometry.dispose()
      quiet.dispose()
      glowing.dispose()
    }
  }
}

function tray() {
  const { left, right, height, depth } = TRAY
  const box = new BoxGeometry(right - left, height, depth).translate(
    (left + right) / 2,
    -height / 2,
    depth / 2
  )
  const normal = box.getAttribute("normal")
  const uv = box.getAttribute("uv")
  for (let i = 0; i < uv.count; i++) {
    const [u, v] = [uv.getX(i), uv.getY(i)]
    const isEnd = normal.getX(i) !== 0
    uv.setXY(
      i,
      isEnd ? (u * depth) / (right - left) : u,
      normal.getY(i) > 0 ? 1 - TOP * (1 - v) : v * (1 - TOP)
    )
  }
  return box
}

/** Lies along x, from its cap at 0. */
function marker(color: string) {
  const white = "#e8e8ea"
  const parts: [length: number, thickness: number, color: string][] = [
    [0.036, 0.86, color],
    [0.014, 1, white],
    [0.056, 1, color],
    [LENGTH - 0.106, 1, white]
  ]
  let from = 0
  return merge(
    parts.map(([length, thickness, color]) => {
      const radius = (THICKNESS / 2) * thickness
      const part = new CylinderGeometry(radius, radius, length, 12)
        .rotateZ(Math.PI / 2)
        .translate(from + length / 2, 0, 0)
      from += length
      return paint(part, color)
    })
  )
}

/** Its felt is on the glass. */
function eraser() {
  const { width, height, depth } = ERASER
  return paint(
    new BoxGeometry(width, height, depth).translate(0, 0, depth / 2),
    "#17171a"
  )
}

function merge(parts: BufferGeometry[]) {
  const whole = mergeGeometries(parts)
  for (const part of parts) part.dispose()
  return whole
}

function paint(geometry: BufferGeometry, color: string) {
  const { r, g, b } = new Color(color)
  const { count } = geometry.getAttribute("position")
  geometry.setAttribute(
    "color",
    new Float32BufferAttribute(
      Array.from({ length: count }, () => [r, g, b]).flat(),
      3
    )
  )
  return geometry
}
