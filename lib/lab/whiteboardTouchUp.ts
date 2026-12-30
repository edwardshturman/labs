import {
  BufferGeometry,
  CustomBlending,
  Float32BufferAttribute,
  Mesh,
  MeshBasicMaterial,
  OneFactor,
  OneMinusSrcAlphaFactor,
  SrcAlphaFactor,
  ZeroFactor,
  type BufferAttribute,
  type Object3D
} from "three"
import type { Glass } from "./whiteboardGlass"

/** What to cover, in metres from the bottom left of the glass, down to its bottom edge. It gets what's above it instead,
 *  mirrored at `mirror`. */
type Patch = { left: number; right: number; top: number; mirror?: number }
const PATCHES: Patch[] = [
  { left: 0.001, right: 0.027, top: 0.105 }, // the plug's cable
  { left: 0.17, right: 0.42, top: 0.064 }, // the plug
  // the markers and the back of the tray. Mirrored from higher up, as there's a screw right above
  { left: 0.38, right: 1.394, top: 0.024, mirror: 0.038 },
  { left: 0.97, right: 1.18, top: 0.072 } // the eraser
]
const FADE = { x: 0.01, y: 0.012 } // metres
const IN_FRONT = 0.0008 // of the glass, but behind the ink

/** The photo of the whiteboard has the things on its tray in it. Hides them, as they'd stick out from behind ours. */
export function touchUpWhiteboard(whiteboard: Object3D, glass: Glass) {
  const { geometry, material: photo } = whiteboard as Mesh<
    BufferGeometry,
    MeshBasicMaterial
  >
  const corner = cornersOf(geometry)
  const position: number[] = []
  const uv: number[] = []
  const color: number[] = []
  const index: number[] = []
  for (const { left, right, top, mirror = top } of PATCHES) {
    const first = position.length / 3
    const columns = [left, left + FADE.x, right - FADE.x, right]
    const rows = [0, top - FADE.y, top]
    for (const [row, y] of rows.entries())
      for (const [column, x] of columns.entries()) {
        const u = x / glass.width
        position.push(x, y, IN_FRONT)
        uv.push(...corner("uv", 2, u, (2 * mirror - y) / glass.height))
        const inside = row < 2 && (column === 1 || column === 2)
        color.push(...corner("color", 3, u, y / glass.height), inside ? 1 : 0)
        if (!row || !column) continue
        const at = first + row * columns.length + column
        const below = at - columns.length
        index.push(below - 1, below, at, below - 1, at, at - 1)
      }
  }
  const patches = new BufferGeometry()
    .setAttribute("position", new Float32BufferAttribute(position, 3))
    .setAttribute("uv", new Float32BufferAttribute(uv, 2))
    .setAttribute("color", new Float32BufferAttribute(color, 4))
    .setIndex(index)
  const material = new MeshBasicMaterial({
    map: photo.map,
    vertexColors: true,
    transparent: true,
    depthWrite: false,
    blending: CustomBlending,
    blendSrc: SrcAlphaFactor,
    blendDst: OneMinusSrcAlphaFactor,
    // leaves the scene's alpha alone: it marks what glows
    blendSrcAlpha: ZeroFactor,
    blendDstAlpha: OneFactor
  })
  const mesh = new Mesh(patches, material)
  mesh.renderOrder = -1 // before the ink
  glass.group.add(mesh)
  return {
    dispose() {
      patches.dispose()
      material.dispose() // the photo is the lab's
    }
  }
}

/** Looks up the photo's coordinates or baked light anywhere on the glass, between its four corners. */
function cornersOf(geometry: BufferGeometry) {
  const position = geometry.getAttribute("position")
  const { min, max } = geometry.boundingBox!
  const nearest = (x: number, y: number) => {
    let best = 0
    let least = Infinity
    for (let i = 0; i < position.count; i++) {
      const away = Math.hypot(
        position.getX(i) - x,
        position.getY(i) - y,
        100 * (position.getZ(i) - max.z) // only its front
      )
      if (away >= least) continue
      best = i
      least = away
    }
    return best
  }
  const corners = [
    nearest(min.x, min.y),
    nearest(max.x, min.y),
    nearest(min.x, max.y),
    nearest(max.x, max.y)
  ]
  return (name: string, size: number, u: number, v: number) => {
    const attribute = geometry.getAttribute(name) as BufferAttribute | undefined
    const weights = [(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v]
    return Array.from({ length: size }, (_, i) =>
      attribute
        ? corners.reduce(
            (sum, at, n) => sum + weights[n] * attribute.getComponent(at, i),
            0
          )
        : 1
    )
  }
}
