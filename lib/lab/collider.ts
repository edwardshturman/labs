import { Box3, BufferAttribute, BufferGeometry, Line3, Vector3 } from "three"
import { MeshBVH } from "three-mesh-bvh"

type Point = { x: number; z: number }
export type Barrier = { a: Point; b: Point }

export const RADIUS = 0.16
/** Cables, rugs and chair casters below this are stepped over. */
const STEP = 0.14
const HEAD = 1.65
const BARRIER_TOP = 2.5
const BARRIER_HALF = 0.02
const MAX_STEP = RADIUS / 3

/** A person-sized upright capsule sliding along the room. Feet stay on the floor, so only x and z move. */
export class Collider {
  private readonly bvh: MeshBVH
  private readonly body = new Line3(
    new Vector3(0, STEP + RADIUS, 0),
    new Vector3(0, HEAD - RADIUS, 0)
  )
  private readonly bounds = new Box3()
  private readonly onWall = new Vector3()
  private readonly onBody = new Vector3()

  /** @param triangles world-space corners, nine numbers per triangle */
  constructor(triangles: number[], barriers: Barrier[]) {
    const all = triangles.slice()
    for (const { a, b } of barriers) addBarrier(all, a, b)
    const geometry = new BufferGeometry()
    geometry.setAttribute(
      "position",
      new BufferAttribute(new Float32Array(all), 3)
    )
    this.bvh = new MeshBVH(geometry)
  }

  /** Moves `at` by (dx, dz), sliding along whatever is in the way. */
  move(at: Point, dx: number, dz: number) {
    const steps = Math.ceil(Math.hypot(dx, dz) / MAX_STEP)
    for (let i = 0; i < steps; i++) {
      const { x, z } = at
      const before = this.pushOut({ x, z }, false)
      at.x += dx / steps
      at.z += dz / steps
      for (let k = 0; k < 5 && this.pushOut(at, true) > 0.001; k++);
      // wedged into a corner: stay put rather than squeeze through
      if (this.pushOut(at, false) > Math.max(0.01, before)) {
        at.x = x
        at.z = z
        return
      }
    }
  }

  /** Deepest overlap with the room, in metres. With `apply`, also moves `at` out of it. */
  pushOut(at: Point, apply: boolean) {
    const { body, bounds, onWall, onBody } = this
    let deepest = 0
    let { x, z } = at
    const place = () => {
      body.start.x = body.end.x = x
      body.start.z = body.end.z = z
    }
    place()
    bounds.min.set(x - RADIUS, STEP, z - RADIUS)
    bounds.max.set(x + RADIUS, HEAD, z + RADIUS)
    this.bvh.shapecast({
      intersectsBounds: (box) => box.intersectsBox(bounds),
      intersectsTriangle: (triangle) => {
        const depth =
          RADIUS - triangle.closestPointToSegment(body, onWall, onBody)
        if (depth <= 0) return
        const px = onBody.x - onWall.x
        const pz = onBody.z - onWall.z
        const length = Math.hypot(px, pz)
        deepest = Math.max(deepest, depth)
        if (!apply || length < 1e-5) return
        x += (px / length) * depth
        z += (pz / length) * depth
        place()
      }
    })
    if (apply) {
      at.x = x
      at.z = z
    }
    return deepest
  }
}

/** An invisible wall: a thin upright box along a -> b. */
function addBarrier(out: number[], a: Point, b: Point) {
  const length = Math.hypot(b.x - a.x, b.z - a.z)
  const nx = (-(b.z - a.z) / length) * BARRIER_HALF
  const nz = ((b.x - a.x) / length) * BARRIER_HALF
  const ring = [
    [a.x + nx, a.z + nz],
    [b.x + nx, b.z + nz],
    [b.x - nx, b.z - nz],
    [a.x - nx, a.z - nz]
  ]
  ring.forEach(([x0, z0], i) => {
    const [x1, z1] = ring[(i + 1) % 4]
    out.push(
      x0,
      0,
      z0,
      x1,
      0,
      z1,
      x1,
      BARRIER_TOP,
      z1,
      x0,
      0,
      z0,
      x1,
      BARRIER_TOP,
      z1,
      x0,
      BARRIER_TOP,
      z0
    )
  })
}
